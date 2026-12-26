import io
import json
import os
import zipfile
from unittest import mock

from fiorino import exports, nace_review, recorder

SUMMARY = {
    "vehicle": "Fiat Fiorino 1.3 Multijet",
    "session": {
        "id": "sess-secret",
        "started_at": "2026-12-18T10:00:00+03:00",
        "connection": "serial",
        "protocol": "ISO 15765-4",
        "start_voltage": 12.4,
        "end_voltage": 12.1,
    },
    "dtcs": {"active": {"status": "read", "codes": ["P0401"]}, "pending": {"status": "skipped"}},
    "quality": {"failed_readings": {"map_kpa": {"no_data": 2}}},
    "phase_stats": {"idle_baseline": {"rpm": {"n": 10, "median": 805}}},
    "guided_tests": [{"id": 1, "status": "complete", "dips": {"dip": 120}, "phase_stats": {}}],
    "observations": ["Bir sınır notu."],
    "audio": [{"file": "audio_1.webm", "source": "mic", "tests": [{"id": 1}]}],
    "events": ["internal event"],
}

OK_BODY = {
    "model": "drex-max-v2.5",
    "answers": {
        "test_gecerli": {"type": "noul", "noul": 0.82, "confidence": 0.82},
        "olagandisi_bulgu": {"type": "noul", "noul": 0.64, "confidence": 0.64},
        "insan_incelemesi": {"type": "noul", "noul": 0.71, "confidence": 0.71},
        "bulgu_alani": {
            "type": "choice",
            "choice": "hava_emme_egr",
            "confidence": 0.6,
            "probabilities": {"hava_emme_egr": 0.6, "veri_kalitesi": 0.4},
        },
        "extra": "ignored",
    },
    "usage": {"input_tokens": 500, "output_tokens": 10},
    "request_id": "req_abc",
    "secret": "ignored",
}


def test_build_state_is_compact_and_identifier_free():
    state = nace_review.build_state(SUMMARY)
    raw = json.dumps(state, ensure_ascii=False)
    assert state["dtcs"] == {"active": ["P0401"]}
    assert state["connection"] == "serial"
    assert "sess-secret" not in raw
    assert "2026-12-18" not in raw
    assert "internal event" not in raw
    assert "audio_1.webm" in raw
    assert list(state["guided_tests"][0]) == ["id", "status", "dips", "phase_stats"]
    payload = nace_review.build_payload(state)
    assert payload["model"] == "drex-max-v2.5"
    assert set(payload["questions"]) == {
        "test_gecerli",
        "olagandisi_bulgu",
        "insan_incelemesi",
        "bulgu_alani",
    }


def test_review_summary_sanitizes_and_never_leaks_key():
    seen = {}

    def transport(url, headers, payload, timeout):
        seen["auth"] = headers["Authorization"]
        seen["payload"] = payload
        return OK_BODY

    result = nace_review.review_summary(SUMMARY, api_key="test-key", transport=transport)
    assert seen["auth"] == "Bearer test-key"
    assert result["ok"] is True
    assert result["answers"]["test_gecerli"]["noul"] == 0.82
    assert result["answers"]["bulgu_alani"]["choice"] == "hava_emme_egr"
    assert "extra" not in result["answers"] and "secret" not in result


def test_review_summary_handles_missing_key_and_failures():
    assert nace_review.review_summary(SUMMARY, api_key="") == {"ok": False, "error": "nace_not_configured"}
    assert nace_review.review_summary({}, api_key="k") == {"ok": False, "error": "no_summary"}

    def boom(url, headers, payload, timeout):
        raise TimeoutError("slow")

    bad = nace_review.review_summary(SUMMARY, api_key="k", transport=boom)
    assert bad["ok"] is False and bad["error"] == "timeout"

    invalid = nace_review.review_summary(
        SUMMARY, api_key="k", transport=lambda *a: {"answers": {"test_gecerli": {"noul": 0.5}}}
    )
    assert invalid["ok"] is False and invalid["error"] == "invalid_response"


def test_ai_bundle_adds_nace_review_when_key_is_set():
    data = recorder.new_session()
    with mock.patch.dict(os.environ, {"NACE_API_KEY": "test-key"}), mock.patch.object(
        nace_review, "review_summary", return_value={"ok": True, "answers": {}}
    ) as review:
        content = exports.output(data, "ai", [])
        review.assert_called_once()
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        assert "nace_karar.json" in z.namelist()
        assert json.loads(z.read("nace_karar.json")) == {"ok": True, "answers": {}}

    with mock.patch.dict(os.environ, {}, clear=True):
        content = exports.output(data, "ai", [])
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        assert "nace_karar.json" not in z.namelist()
