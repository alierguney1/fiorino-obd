import csv
import io
import json
import os
import zipfile
from pathlib import Path

from . import ai_report
from .protocol import FIELDS

NAME = "fiorino_obd_session"
HOME = Path.home() / "FiorinoOBD" / "sessions"


def to_csv(data):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    fields = ("t_ms", "phase", "test_id", *FIELDS)
    writer.writerow([*fields, "rail_pid", *(k + "_t_ms" for k in FIELDS), "raw"])
    for r in data["telemetry"]:
        writer.writerow(
            ["null" if r[k] is None else r[k] for k in fields]
            + [
                data["meta"].get("rail_pid") or "null",
                *(r["raw"].get(k, {}).get("t_ms", "null") for k in FIELDS),
                json.dumps(r["raw"], ensure_ascii=False, separators=(",", ":")),
            ]
        )
    return stream.getvalue().encode("utf-8-sig")


def ai_bundle(data, clips):
    """Everything an AI reviewer needs in one archive."""
    report = ai_report.summary(data)
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("ai_report.md", ai_report.markdown(report))
        z.writestr(
            "ai_summary.json", json.dumps(report, ensure_ascii=False, indent=1, allow_nan=False)
        )
        z.writestr("telemetry.csv", ai_report.telemetry_csv(data))
        z.writestr(NAME + ".json", output(data, "json"))
        for clip in clips:
            # Compressed audio does not shrink further.
            z.writestr(clip["file"], clip["content"], compress_type=zipfile.ZIP_STORED)
    return stream.getvalue()


def output(data, kind, clips=()):
    if kind == "ai":
        return ai_bundle(data, clips)
    if kind == "csv":
        return to_csv(data)
    content = json.dumps(
        data, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode()
    if kind == "json":
        return content
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr(NAME + ".json", content)
        z.writestr(NAME + ".csv", to_csv(data))
    return stream.getvalue()


def save(data):
    directory = HOME / data["meta"]["session_id"]
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    for ext in ("json", "csv"):
        target = directory / f"{NAME}.{ext}"
        tmp = target.with_suffix("." + ext + ".part")
        with open(tmp, "wb") as f:
            os.chmod(tmp, 0o600)
            f.write(output(data, ext))
        tmp.replace(target)


def save_audio(session_id, name, content):
    directory = HOME / session_id
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = directory / name
    tmp = target.with_name(name + ".part")
    with open(tmp, "wb") as f:
        os.chmod(tmp, 0o600)
        f.write(content)
    tmp.replace(target)
