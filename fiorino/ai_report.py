"""Compact, self-describing session report for a human or an AI reviewer.

Only measured values are summarised. Nothing here diagnoses a fault: the report states
what was read, how well it was read and what is missing, then hands over a prompt.
"""

import csv
import io
import json
import re
from collections import Counter
from statistics import mean, median, pstdev

from . import analysis
from .protocol import FIELDS

LABELS = {
    "rpm": ("Motor devri", "d/dk"),
    "rail_bar": ("Rail basıncı", "bar"),
    "map_kpa": ("Manifold basıncı (MAP)", "kPa"),
    "maf_gps": ("Hava kütlesi (MAF)", "g/s"),
    "coolant_c": ("Motor suyu sıcaklığı", "°C"),
    "iat_c": ("Emme havası sıcaklığı", "°C"),
    "egr_cmd_pct": ("EGR komutu", "%"),
    "egr_err_pct": ("EGR hatası", "%"),
    "load_pct": ("Hesaplanan yük", "%"),
    "module_volt": ("ECU besleme gerilimi", "V"),
    "speed_kph": ("Araç hızı", "km/h"),
    "volt": ("Adaptör akü gerilimi (ATRV)", "V"),
}
PHASE_TEXT = {key: text for _, key, text in analysis.PHASES}
PHASE_TEXT["live"] = "Test dışı serbest kayıt"
VIN_CMDS = ("0902", "22F190")
PROMPT = """Sen deneyimli bir dizel motor teşhis uzmanısın. Ekteki veriler 2009 model
Fiat Fiorino 1.3 Multijet (199A2000, Euro 4, Magneti Marelli MJD 6F3, common rail)
aracından ELM327 uyumlu bir OBD-II adaptörüyle, araç hareketsizken alındı.

Dosyalar:
- ai_report.md: bu özet. Ölçüm kapsamı, faz bazında istatistikler, gaz bırakma
  düşüşleri, arıza kodları, veri kalitesi ve eksikler.
- ai_summary.json: aynı özetin makine okunur hali.
- telemetry.csv: tüm geçerli ölçümler. t_s saniye, boş hücre ölçüm yok demektir.
- fiorino_obd_session.json: ham adaptör yanıtları dahil tam kayıt.
- audio_*: varsa motor sesi. Rapordaki "Ses kayıtları" bölümü, test fazlarının ses
  dosyasındaki saniyelerini verir. Uygulamanın sesli yönergeleri ve bip sesi kayıtta
  duyulabilir. Zaman hizalamak için bunları kullanabilirsin.

Lütfen:
1. Önce veri kalitesini değerlendir. Örnekleme hızı, eksik kanallar ve motor sıcaklığı
   yorumları nasıl sınırlıyor, söyle.
2. Rölanti kararlılığını, iki gaz bırakmadaki devir düşüşünü ve toparlanmayı, rail
   basıncının bu anlardaki davranışını yorumla. Değerleri sayıyla an.
3. Arıza kodlarını açıkla. Kayıtlı kodun şu an aktif olmayabileceğini belirt.
4. Ses kaydı varsa fazlara göre dinle. Vuruntu, tekleme, düzensiz rölanti, turbo veya
   enjektör sesi gibi bulguları zaman damgasıyla yaz ve telemetriyle karşılaştır.
5. Olası nedenleri olasılık sırasıyla ver. Her biri için hangi verinin desteklediğini,
   hangisinin çeliştiğini ve onu doğrulamak için hangi ek testin gerektiğini yaz.
6. Kesin teşhis koyma. Ölçülmeyen bir değeri varsayma. Üretici bloklarının anlamını
   kesin biliyormuş gibi yorumlama.
"""


def stats(values):
    v = [x for x in values if x is not None]
    if not v:
        return None
    digits = 2 if max(abs(x) for x in v) < 100 else 1
    return dict(
        n=len(v),
        min=round(min(v), digits),
        median=round(median(v), digits),
        mean=round(mean(v), digits),
        max=round(max(v), digits),
        stdev=round(pstdev(v), digits) if len(v) > 1 else 0,
    )


def by_phase(rows):
    """Per field and phase, using each reading's own phase tag."""
    out = {}
    for row in rows:
        for key, item in row["raw"].items():
            if item.get("value") is None:
                continue
            out.setdefault(item.get("phase") or "live", {}).setdefault(key, []).append(
                item["value"]
            )
    order = [key for _, key, _ in analysis.PHASES] + ["live"]
    return {
        tag: {key: stats(vals) for key, vals in out[tag].items()} for tag in order if tag in out
    }


def quality(data):
    rows = data["telemetry"]
    valid = Counter()
    errors = {}
    durations = {}
    for row in rows:
        for key, item in row["raw"].items():
            if item.get("value") is not None:
                valid[key] += 1
                if item.get("duration_ms") is not None:
                    durations.setdefault(key, []).append(item["duration_ms"])
            else:
                errors.setdefault(key, Counter())[item.get("error") or "null"] += 1
    span = (rows[-1]["t_ms"] - rows[0]["t_ms"]) / 1000 if len(rows) > 1 else 0
    return dict(
        rows=len(rows),
        span_s=round(span, 1),
        valid_readings=dict(valid),
        failed_readings={k: dict(v) for k, v in errors.items()},
        median_query_ms={k: round(median(v), 1) for k, v in durations.items()},
        sampling_hz_by_field=data["meta"].get("sampling_hz_by_field"),
        never_read=[k for k in FIELDS if not valid[k]],
    )


def ascii_text(payload_hex, skip):
    try:
        raw = bytes.fromhex(payload_hex)[skip:]
    except (TypeError, ValueError):
        return None
    text = "".join(chr(b) for b in raw if 32 <= b < 127).strip()
    return text if len(text) >= 3 else None


def ecu_ids(snap):
    out = {}
    for cmd, entry in snap.get("ecu_ids", {}).items():
        if not entry or not entry.get("payload_hex"):
            continue
        skip = 3 if cmd.startswith("09") else len(cmd) // 2
        text = ascii_text(entry["payload_hex"], skip)
        if text and cmd in VIN_CMDS:
            # Keep maker, model and year characters. Hide the serial number.
            text = re.sub(r"[A-Z0-9]{6}$", "******", text)
        out[cmd] = text or entry["payload_hex"]
    return out


def dtc_view(dtcs):
    out = {}
    for kind, entry in (dtcs or {}).items():
        if entry is None:
            out[kind] = dict(status="not_requested")
        elif isinstance(entry.get("value"), list):
            out[kind] = dict(status="read", codes=entry["value"])
        elif entry.get("payload_hex"):
            out[kind] = dict(status="raw", payload_hex=entry["payload_hex"])
        else:
            out[kind] = dict(status="failed", error=entry.get("error"), nrc=entry.get("nrc"))
    return out


def marelli_view(snap):
    blocks = {**snap.get("positive_mode21_blocks", {}), **snap.get("positive_mode22_dids", {})}
    items = {}
    for cmd, reads in blocks.items():
        last = reads[-1]
        items[cmd] = dict(
            payload_hex=[r["payload_hex"] for r in reads],
            changed_byte_offsets=last.get("changed_byte_offsets"),
            interval_ms=last.get("interval_ms"),
        )
    return dict(
        status=snap.get("status"),
        advanced=snap.get("advanced"),
        session_confirmed=snap.get("session_confirmed"),
        error=snap.get("error"),
        ecu_ids=ecu_ids(snap),
        positive_blocks=len(items),
        changing_blocks=sorted(k for k, v in items.items() if v["changed_byte_offsets"]),
        blocks=items,
    )


def audio_view(data):
    out = []
    for clip in data.get("audio", []):
        item = dict(clip)
        start = clip.get("start_ms")
        item["tests"] = []
        if start is not None:
            for test in data["guided_tests"]:
                item["tests"].append(
                    dict(
                        test_id=test["id"],
                        phases=[
                            dict(
                                phase=p["phase"],
                                audio_s=round(
                                    (test["start_ms"] + p["offset_ms"] - start) / 1000, 2
                                ),
                            )
                            for p in test["phases"]
                        ],
                        end_audio_s=round((test["end_ms"] - start) / 1000, 2)
                        if test.get("end_ms") is not None
                        else None,
                    )
                )
        out.append(item)
    return out


def observations(data, phase_stats, q):
    """Plain checks on measurement validity. Not a diagnosis."""
    notes = []
    tests = [t for t in data["guided_tests"] if t.get("status") == "complete"]
    if not tests:
        notes.append("Tamamlanmış güdümlü test yok. Düşüş ve toparlanma değerlendirilemez.")
    coolant = [s["coolant_c"]["median"] for s in phase_stats.values() if s.get("coolant_c")]
    if coolant and min(coolant) < 70:
        notes.append(
            f"Motor suyu {min(coolant)} °C ölçüldü. Motor tam ısınmamış olabilir. "
            "Rölanti ve düşüş değerleri sıcak motordan farklı olabilir."
        )
    if not coolant:
        notes.append("Motor suyu sıcaklığı okunamadı. Isınma durumu bilinmiyor.")
    hz = (data["meta"].get("sampling_hz_by_field") or {}).get("rpm")
    if hz is not None and hz < 5:
        notes.append(
            f"Devir örnekleme hızı {hz} Hz. Kısa süreli düşüşler kaçırılmış olabilir. "
            "Minimum devir gerçekte daha düşük olabilir."
        )
    if data["meta"].get("rail_pid") is None:
        notes.append("ECU rail basıncı PID'i bildirmedi. Rail yorumu yapılamaz.")
    for key in ("rpm", "rail_bar"):
        if key in q["never_read"] and q["rows"]:
            notes.append(f"{LABELS[key][0]} hiç geçerli okunamadı.")
    idle = phase_stats.get("idle_baseline", {}).get("rpm")
    if idle and idle["n"] < 10:
        notes.append(f"Rölanti bazında yalnız {idle['n']} devir örneği var.")
    if not data.get("audio"):
        notes.append("Ses kaydı eklenmedi.")
    return notes


def summary(data):
    rows = data["telemetry"]
    phase_stats = by_phase(rows)
    q = quality(data)
    tests = []
    for test in data["guided_tests"]:
        tests.append(
            dict(
                id=test["id"],
                status=test["status"],
                start_ms=test["start_ms"],
                end_ms=test.get("end_ms"),
                phases=test["phases"],
                dips=test.get("summary"),
                phase_stats=by_phase([r for r in rows if r.get("test_id") == test["id"]]),
            )
        )
    meta = data["meta"]
    return dict(
        vehicle="Fiat Fiorino 1.3 Multijet 2009, 199A2000, Euro 4, Magneti Marelli MJD 6F3",
        session=dict(
            id=meta.get("session_id"),
            started_at=meta.get("started_at"),
            ended_at=meta.get("ended_at"),
            connection=meta.get("connection_type"),
            elm_version=meta.get("elm_version"),
            protocol=meta.get("protocol"),
            ecu=meta.get("ecu_source"),
            rail_pid=meta.get("rail_pid"),
            rail_reference=meta.get("rail_reference"),
            start_voltage=meta.get("start_voltage"),
            end_voltage=meta.get("end_voltage"),
            priority_sampling=meta.get("focus"),
        ),
        units={k: v[1] for k, v in LABELS.items()},
        supported_mode01_pids=data.get("supported_mode01_pids"),
        dtcs=dtc_view(data.get("dtcs")),
        quality=q,
        phase_stats=phase_stats,
        guided_tests=tests,
        marelli_6f3=marelli_view(data.get("marelli_6f3_snapshot") or {}),
        audio=audio_view(data),
        observations=observations(data, phase_stats, q),
        events=[e["message"] for e in data.get("events", [])[-30:]],
    )


def fmt(n):
    if n is None:
        return "—"
    if isinstance(n, float):
        return f"{n:.2f}".rstrip("0").rstrip(".")
    return str(n)


def table(phase_stats):
    lines = []
    for tag, fields in phase_stats.items():
        lines += [
            f"\n**{tag}** · {PHASE_TEXT.get(tag, tag)}\n",
            "| Kanal | Birim | n | min | medyan | ort. | maks | std |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for key in FIELDS:
            s = fields.get(key)
            if not s:
                continue
            name, unit = LABELS[key]
            lines.append(
                f"| {name} | {unit} | {s['n']} | {fmt(s['min'])} | {fmt(s['median'])} | "
                f"{fmt(s['mean'])} | {fmt(s['max'])} | {fmt(s['stdev'])} |"
            )
    return lines


def markdown(s):
    ses = s["session"]
    q = s["quality"]
    out = [
        "# Fiorino OBD · Yapay zekâ değerlendirme raporu",
        "",
        f"**Araç** {s['vehicle']}",
        "",
        "Bu rapor uygulamanın ölçtüğü değerlerin özetidir. Teşhis içermez. "
        "Sonda bir yapay zekâya verilecek hazır talimat var.",
        "",
        "## Oturum",
        "",
        f"- Oturum: `{ses['id']}` · {ses['started_at'] or '—'} → {ses['ended_at'] or '—'}",
        f"- Bağlantı: {ses['connection'] or '—'} · ELM: {ses['elm_version'] or '—'}",
        f"- Protokol: {ses['protocol'] or '—'} · ECU adresi: {ses['ecu'] or '—'}",
        f"- Rail PID: {ses['rail_pid'] or 'yok'} ({ses['rail_reference'] or '—'})",
        f"- Akü (ATRV): başta {fmt(ses['start_voltage'])} V · sonda {fmt(ses['end_voltage'])} V",
        f"- Desteklenen mod 01 PID'leri: {', '.join(s['supported_mode01_pids'] or []) or '—'}",
        "",
        "## Ölçüm geçerliliği notları",
        "",
        *(f"- {n}" for n in s["observations"] or ["Belirgin bir sınır tespit edilmedi."]),
        "",
        "## Arıza kodları",
        "",
    ]
    names = {
        "active": "Kayıtlı (03)",
        "pending": "Bekleyen (07)",
        "permanent": "Kalıcı (0A)",
        "uds": "UDS (1902FF)",
        "kwp": "KWP (1800FF00)",
    }
    for kind, d in s["dtcs"].items():
        label = names.get(kind, kind)
        if d["status"] == "read":
            out.append(f"- {label}: {', '.join(d['codes']) or 'kod yok'}")
        elif d["status"] == "raw":
            out.append(f"- {label}: ham yanıt `{d['payload_hex']}`")
        elif d["status"] == "failed":
            out.append(f"- {label}: okunamadı ({d.get('nrc') or d.get('error')})")
        else:
            out.append(f"- {label}: istenmedi")
    out += [
        "",
        "Kayıtlı kod tek başına arızanın şu anda aktif olduğunu göstermez.",
        "",
        "## Güdümlü testler",
    ]
    if not s["guided_tests"]:
        out += ["", "Güdümlü test yapılmadı."]
    for t in s["guided_tests"]:
        out += ["", f"### Test {t['id']} · {t['status']}", ""]
        for d in t["dips"] or []:
            out.append(
                f"- **{d['phase']}**: baz {fmt(d['baseline_idle_rpm'])} d/dk, "
                f"minimum {fmt(d['min_rpm'])} d/dk, düşüş {fmt(d['undershoot_rpm'])} d/dk, "
                f"toparlanma {fmt(d['recovery_time_ms'])} ms, düşüşte en düşük rail "
                f"{fmt(d['min_rail_bar_during_dip'])} bar, en düşük devirde rail "
                f"{fmt(d['rail_at_min_rpm_bar'])} bar (zaman farkı {fmt(d['rail_offset_ms'])} ms), "
                f"{d['valid_rpm_samples']} devir / {d['valid_rail_samples']} rail örneği"
            )
        out += table(t["phase_stats"])
    if "live" in s["phase_stats"]:
        out += ["", "## Test dışı kayıt", *table({"live": s["phase_stats"]["live"]})]
    out += [
        "",
        "## Veri kalitesi",
        "",
        f"- {q['rows']} tur, {fmt(q['span_s'])} sn",
        f"- Kanal başına örnekleme (Hz): {json.dumps(q['sampling_hz_by_field'], ensure_ascii=False)}",
        f"- Sorgu süresi medyanı (ms): {json.dumps(q['median_query_ms'], ensure_ascii=False)}",
        f"- Başarısız okumalar: {json.dumps(q['failed_readings'], ensure_ascii=False)}",
        f"- Hiç okunamayan kanallar: {', '.join(q['never_read']) or 'yok'}",
        "",
        "## Marelli 6F3 derin tarama",
        "",
    ]
    m = s["marelli_6f3"]
    if not m["status"]:
        out.append("Derin tarama yapılmadı.")
    else:
        out += [
            f"- Durum: {m['status']}{' · ' + m['error'] if m['error'] else ''}",
            f"- Gelişmiş: {m['advanced']} · teşhis oturumu onaylı: {m['session_confirmed']}",
            f"- Pozitif blok: {m['positive_blocks']} · değişen blok: "
            f"{', '.join(m['changing_blocks']) or 'yok'}",
            "- Üretici bloklarının anlamı doğrulanmadı. Ham baytlar ai_summary.json içinde.",
        ]
        for cmd, text in m["ecu_ids"].items():
            out.append(f"- Kimlik `{cmd}`: {text}")
    out += ["", "## Ses kayıtları", ""]
    if not s["audio"]:
        out.append("Ses kaydı yok.")
    for a in s["audio"]:
        sync = a.get("sync") or {}
        if a.get("start_ms") is None:
            start = "başlangıç zamanı bilinmiyor; sesli yönergelerle hizalayın"
        elif sync.get("method") == "loudness_rpm_correlation":
            start = (
                f"oturum saatinde {a['start_ms']} ms'de başladı; ses yüksekliği ile devir "
                f"eğrisi eşleştirilerek hizalandı (r={sync.get('r')}, ±0,1–0,3 sn). "
                "Sesli yönergelerle doğrulayın"
            )
        else:
            start = f"oturum saatinde {a['start_ms']} ms'de başladı; Mac saatiyle hizalı"
        out.append(f"- `{a['file']}` · {a['source']} · {a['mime']} · {start}")
        for t in a["tests"]:
            marks = ", ".join(f"{p['phase']} {fmt(p['audio_s'])} sn" for p in t["phases"])
            out.append(f"  - Test {t['test_id']}: {marks}, bitiş {fmt(t['end_audio_s'])} sn")
    out += ["", "## Yapay zekâ için talimat", "", "```text", PROMPT.strip(), "```", ""]
    return "\n".join(out)


def telemetry_csv(data):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["t_s", "test_id", "phase", *FIELDS])
    for row in data["telemetry"]:
        writer.writerow(
            [
                round(row["t_ms"] / 1000, 3),
                row.get("test_id") or "",
                row.get("phase") or "",
                *("" if row.get(k) is None else row[k] for k in FIELDS),
            ]
        )
    return stream.getvalue().encode("utf-8")
