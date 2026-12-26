"""Optional Nace Drex review of a Fiorino OBD ``ai_summary.json``.

The review answers four decision questions without diagnosing a fault:
``test_gecerli`` (is the guided test valid?), ``olagandisi_bulgu`` (is there an
abnormal finding worth flagging?), ``insan_incelemesi`` (should a human look?)
and ``bulgu_alani`` (which area does the finding belong to?).

The API key is read from ``NACE_API_KEY`` only; nothing is logged or stored.
Without a key the module is inert and the offline report/export works as before.

CLI::

    python -m fiorino.nace_review ai_summary.json --out nace_karar.json
    python -m fiorino.nace_review ai_summary.json --dry-run
"""

from __future__ import annotations

import argparse
import json
import os
import time
import urllib.error
import urllib.request
from typing import Any, Callable

NACE_URL = "https://console.nace.ai/v1/systemone"
DEFAULT_MODEL = "drex-max-v2.5"
_RETRY_STATUS = {429, 500, 503, 529}
_BULGU_ALANLARI = (
    "motor_mekanik",
    "rail_yakit",
    "atesleme_enjeksiyon",
    "hava_emme_egr",
    "elektrik_aku",
    "veri_kalitesi",
    "belirgin_sorun_yok",
)

Transport = Callable[[str, dict[str, str], dict[str, Any], float], dict[str, Any]]


def _noul(instructions: str, true: str, false: str) -> dict[str, Any]:
    return {"type": "noul", "instructions": instructions, "criteria": {"true": true, "false": false}}


def _choice(instructions: str, criteria: dict[str, str]) -> dict[str, Any]:
    return {"type": "choice", "instructions": instructions, "criteria": criteria}


_QUESTIONS: dict[str, Any] = {
    "test_gecerli": _noul(
        "Is the guided OBD test in this summary valid enough to judge idle stability and the two "
        "deceleration dips (adequate rpm/rail pressure coverage, engine warm, no dominant data-quality blocker)?",
        "Required channels were captured for the phases, the engine was warm enough and no blocker invalidates the test.",
        "Missing channels, a cold engine, failed reads or another data-quality blocker limit the conclusions.",
    ),
    "olagandisi_bulgu": _noul(
        "Does the summary contain an abnormal finding worth flagging to a human (fault code, unstable idle, "
        "anomalous dip/recovery, unexpected rail pressure or voltage)? A stored fault code alone does not prove "
        "it is currently active.",
        "At least one concrete abnormal reading, dip, code or inconsistency is present in the measured summary.",
        "The measured values are unremarkable; a stored code alone without supporting readings is not an active finding.",
    ),
    "insan_incelemesi": _noul(
        "Should a human mechanic review this session before any conclusion is trusted (missing data, cold engine, "
        "failed reads, unexpected values or a safety-relevant finding)?",
        "A human should check the session or vehicle because of data limits or a potentially important finding.",
        "The summary is adequate for a routine first-pass review; no human escalation is specifically indicated.",
    ),
    "bulgu_alani": _choice(
        "Which area best matches the main finding or limitation in this summary? Pick one.",
        {
            "motor_mekanik": "Mechanical engine behaviour such as idle stability or a deceleration dip.",
            "rail_yakit": "Common-rail fuel pressure or fuel delivery.",
            "atesleme_enjeksiyon": "Ignition, injectors or combustion.",
            "hava_emme_egr": "Intake air, MAP/MAF, EGR or turbo air path.",
            "elektrik_aku": "Battery, charging voltage or electrical supply.",
            "veri_kalitesi": "Data coverage, sampling, missing channels or failed reads dominate the summary.",
            "belirgin_sorun_yok": "No notable finding; routine values.",
        },
    ),
}


def build_state(summary: dict[str, Any]) -> dict[str, Any]:
    """Compact, identifier-free state from an ``ai_summary.json`` object."""
    session = summary.get("session") or {}
    dtcs = {}
    for kind, item in (summary.get("dtcs") or {}).items():
        if isinstance(item, dict):
            if item.get("status") == "read":
                dtcs[kind] = list(item.get("codes") or [])
            elif item.get("status") == "raw":
                dtcs[kind] = "raw_response"
            elif item.get("status") == "failed":
                dtcs[kind] = f"failed:{item.get('nrc') or item.get('error') or 'error'}"
    state: dict[str, Any] = {
        "vehicle": summary.get("vehicle"),
        "connection": session.get("connection"),
        "protocol": session.get("protocol"),
        "start_voltage": session.get("start_voltage"),
        "end_voltage": session.get("end_voltage"),
        "dtcs": dtcs,
        "quality": summary.get("quality") or {},
        "phase_stats": summary.get("phase_stats") or {},
        "guided_tests": [
            {
                "id": t.get("id"),
                "status": t.get("status"),
                "dips": t.get("dips"),
                "phase_stats": t.get("phase_stats") or {},
            }
            for t in (summary.get("guided_tests") or [])
        ],
        "observations": list(summary.get("observations") or []),
    }
    audio = summary.get("audio") or []
    if audio:
        state["audio"] = [
            {"file": a.get("file"), "source": a.get("source"), "tests": len(a.get("tests") or [])}
            for a in audio
            if isinstance(a, dict)
        ]
    return {k: v for k, v in state.items() if v not in (None, {}, [])}


def build_payload(state: dict[str, Any], model: str = DEFAULT_MODEL) -> dict[str, Any]:
    return {"model": model, "state": state, "questions": _QUESTIONS}


def _default_transport(url: str, headers: dict[str, str], payload: dict[str, Any], timeout: float) -> dict[str, Any]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST", headers=headers)
    last: Exception | None = None
    for attempt in (1, 2):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            last = exc
            if exc.code in _RETRY_STATUS and attempt == 1:
                time.sleep(0.5)
                continue
            raise
        except (urllib.error.URLError, TimeoutError) as exc:
            last = exc
            if attempt == 1:
                time.sleep(0.5)
                continue
            raise
    raise RuntimeError(f"Nace request failed: {last}")


def _error_name(exc: BaseException) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        if exc.code in (401, 403):
            return "nace_auth_error"
        if exc.code == 429:
            return "rate_limited"
        return "nace_unavailable"
    if isinstance(exc, TimeoutError) or type(exc).__name__ in ("TimeoutError", "AbortError"):
        return "timeout"
    return "network"


def _bool(v: Any) -> bool:
    return isinstance(v, bool) or (isinstance(v, (int, float)) and not isinstance(v, bool))


def sanitize_answers(answers: Any) -> dict[str, Any] | None:
    if not isinstance(answers, dict):
        return None
    out: dict[str, Any] = {}
    for qid in ("test_gecerli", "olagandisi_bulgu", "insan_incelemesi"):
        ans = answers.get(qid)
        if not isinstance(ans, dict) or not _bool(ans.get("noul")):
            return None
        out[qid] = {
            "type": "noul",
            "noul": float(ans["noul"]),
            "confidence": float(ans["confidence"]) if _bool(ans.get("confidence")) else None,
        }
    karar = answers.get("bulgu_alani")
    if not isinstance(karar, dict) or not isinstance(karar.get("choice"), str):
        return None
    probs = {
        str(k): float(v)
        for k, v in (karar.get("probabilities") or {}).items()
        if isinstance(k, str) and _bool(v)
    }
    out["bulgu_alani"] = {
        "type": "choice",
        "choice": karar["choice"],
        "confidence": float(karar["confidence"]) if _bool(karar.get("confidence")) else None,
        "probabilities": probs,
    }
    return out


def _usage(raw: Any) -> dict[str, int]:
    raw = raw if isinstance(raw, dict) else {}
    out = {}
    for key in ("input_tokens", "output_tokens"):
        val = raw.get(key)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            out[key] = int(val)
    return out


def review_summary(
    summary: dict[str, Any],
    *,
    api_key: str | None = None,
    model: str | None = None,
    transport: Transport | None = None,
    timeout: float = 8.0,
    api_url: str | None = None,
) -> dict[str, Any]:
    """Ask Nace Drex for a bounded review; never raises and never returns the API key."""
    key = str(api_key if api_key is not None else os.environ.get("NACE_API_KEY", "")).strip()
    if not key:
        return {"ok": False, "error": "nace_not_configured"}
    if not isinstance(summary, dict) or not summary:
        return {"ok": False, "error": "no_summary"}
    state = build_state(summary)
    if not state:
        return {"ok": False, "error": "no_summary"}
    used_model = model or os.environ.get("NACE_MODEL") or DEFAULT_MODEL
    url = api_url or os.environ.get("NACE_API_URL") or NACE_URL
    payload = build_payload(state, used_model)
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    send = transport or _default_transport
    started = time.perf_counter()
    try:
        body = send(url, headers, payload, timeout)
    except BaseException as exc:  # noqa: BLE001 - optional feature must never break the report
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        return {"ok": False, "error": _error_name(exc), "latency_ms": round((time.perf_counter() - started) * 1000)}
    answers = sanitize_answers(body.get("answers") if isinstance(body, dict) else None)
    if answers is None:
        return {"ok": False, "error": "invalid_response", "latency_ms": round((time.perf_counter() - started) * 1000)}
    return {
        "ok": True,
        "model": body.get("model") or used_model,
        "answers": answers,
        "usage": _usage(body.get("usage")),
        "request_id": body.get("request_id"),
        "latency_ms": round((time.perf_counter() - started) * 1000),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Nace Drex review of a Fiorino ai_summary.json")
    ap.add_argument("summary", help="ai_summary.json path")
    ap.add_argument("--out", help="write review JSON here (default: stdout)")
    ap.add_argument("--model", default=os.environ.get("NACE_MODEL") or DEFAULT_MODEL)
    ap.add_argument("--dry-run", action="store_true", help="print compact state and size without calling Nace")
    args = ap.parse_args(argv)
    with open(args.summary, encoding="utf-8") as fh:
        summary = json.load(fh)
    state = build_state(summary)
    if args.dry_run:
        text = json.dumps(build_payload(state, args.model), ensure_ascii=False)
        print(f"state_chars={len(json.dumps(state, ensure_ascii=False))} payload_chars={len(text)}")
        print(json.dumps(state, ensure_ascii=False, indent=1))
        return 0
    result = review_summary(summary, model=args.model)
    out = json.dumps(result, ensure_ascii=False, indent=1)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(out + "\n")
        print(f"yazıldı: {args.out} (ok={result.get('ok')})")
    else:
        print(out)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
