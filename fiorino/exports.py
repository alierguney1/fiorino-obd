import csv
import io
import json
import os
import zipfile
from pathlib import Path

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


def output(data, kind):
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
