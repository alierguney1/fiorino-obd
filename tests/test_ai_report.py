import io
import json
import unittest
import zipfile
from unittest import mock

from fastapi.testclient import TestClient

from obdlogger import ai_report, analysis, exports, recorder
from obdlogger.server import create_app


def reading(t, value, phase, key):
    return dict(command=key, t_ms=t, value=value, phase=phase, duration_ms=30.0, error=None)


def session():
    data = recorder.new_session()
    data["meta"].update(
        started_at="2026-12-18T10:00:00.000+03:00",
        rail_pid="0123",
        rail_reference="gauge",
        sampling_hz_by_field={"rpm": 8.5},
    )
    test = dict(
        id=1,
        start_ms=1000,
        end_ms=61000,
        status="complete",
        row_start=0,
        phases=[dict(offset_ms=s * 1000, phase=k) for s, k, _ in analysis.PHASES],
    )
    rows = []
    for i in range(600):
        t = 1000 + i * 100
        tag = analysis.phase(t - 1000)
        rpm = 805 if tag.startswith("idle") else 1900 if tag.startswith("hold") else 760
        row = dict(t_ms=t, phase=tag, test_id=1, raw={})
        row["raw"]["rpm"] = reading(t, rpm, tag, "010C")
        row["raw"]["rail_bar"] = reading(t + 30, 290.0, tag, "0123")
        if i % 10 == 0:
            row["raw"]["coolant_c"] = reading(t + 60, 85, tag, "0105")
        if i % 10 == 5:
            row["raw"]["map_kpa"] = dict(
                command="010B", t_ms=t + 60, value=None, phase=tag, error="no_data"
            )
        for k in ("rpm", "rail_bar", "coolant_c", "map_kpa"):
            row[k] = row["raw"].get(k, {}).get("value")
        rows.append(row)
    test["summary"] = analysis.summary(rows)
    data["telemetry"] = rows
    data["guided_tests"] = [test]
    data["dtcs"]["active"] = dict(value=["P0401"], payload_hex="430101", error=None)
    data["marelli_6f3_snapshot"]["status"] = "complete"
    vin = "TSTVN000000123456".encode().hex().upper()
    data["marelli_6f3_snapshot"]["ecu_ids"]["0902"] = dict(payload_hex="490201" + vin)
    data["audio"] = [dict(file="audio_1.webm", source="mic", mime="audio/webm", start_ms=500)]
    return data


class Report(unittest.TestCase):
    def test_summary(self):
        s = ai_report.summary(session())
        idle = s["phase_stats"]["idle_baseline"]["rpm"]
        self.assertEqual((idle["median"], idle["stdev"]), (805, 0))
        self.assertEqual(s["dtcs"]["active"], dict(status="read", codes=["P0401"]))
        self.assertEqual(s["quality"]["failed_readings"]["map_kpa"]["no_data"], 60)
        self.assertIn("map_kpa", s["quality"]["never_read"])
        # Serial digits stay private.
        self.assertEqual(s["marelli_6f3"]["ecu_ids"]["0902"], "TSTVN000000******")
        phases = s["audio"][0]["tests"][0]["phases"]
        self.assertEqual(phases[0], dict(phase="idle_baseline", audio_s=0.5))
        self.assertEqual(phases[2], dict(phase="decel_dip_1", audio_s=25.5))
        json.dumps(s, allow_nan=False)

    def test_markdown(self):
        text = ai_report.markdown(ai_report.summary(session()))
        for part in (
            "P0401",
            "idle_baseline",
            "decel_dip_1 25.5 sn",
            "Yapay zekâ için talimat",
        ):
            self.assertIn(part, text)
        self.assertNotIn("123456", text)

    def test_empty_session(self):
        data = recorder.new_session()
        s = ai_report.summary(data)
        self.assertIn("Tamamlanmış güdümlü test yok", " ".join(s["observations"]))
        self.assertIn("Güdümlü test yapılmadı", ai_report.markdown(s))

    def test_vehicle_is_optional(self):
        self.assertEqual(ai_report.summary(recorder.new_session())["vehicle"], "Belirtilmedi")
        data = recorder.Recorder("2015 model, 1.5 dizel").export()
        text = ai_report.markdown(ai_report.summary(data))
        self.assertIn("**Araç** 2015 model, 1.5 dizel", text)

    def test_cold_engine_note(self):
        data = session()
        for row in data["telemetry"]:
            if "coolant_c" in row["raw"]:
                row["raw"]["coolant_c"]["value"] = 45
        notes = " ".join(ai_report.summary(data)["observations"])
        self.assertIn("tam ısınmamış", notes)

    def test_bundle(self):
        clip = dict(file="audio_1.webm", content=b"\x1a\x45\xdf\xa3" * 200)
        content = exports.output(session(), "ai", [clip])
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            self.assertEqual(
                sorted(z.namelist()),
                sorted(
                    [
                        "ai_report.md",
                        "ai_summary.json",
                        "telemetry.csv",
                        exports.NAME + ".json",
                        "audio_1.webm",
                    ]
                ),
            )
            self.assertEqual(z.read("audio_1.webm"), clip["content"])
            lines = z.read("telemetry.csv").decode().splitlines()
            self.assertEqual(len(lines), 601)
            self.assertTrue(lines[1].startswith("1.0,1,idle_baseline,805"))


class Upload(unittest.TestCase):
    def setUp(self):
        self.app = create_app("test-only")
        self.client = TestClient(self.app)
        self.key = {"X-OBD-Key": "test-only"}
        self.body = b"\x00" * 2048

    def post(self, query, mime="audio/mp4", body=None):
        return self.client.post(
            "/api/audio?" + query,
            headers={**self.key, "Content-Type": mime},
            content=self.body if body is None else body,
        )

    def test_requires_session(self):
        self.assertEqual(self.post("source=file").status_code, 409)
        self.assertEqual(
            self.client.post("/api/audio?source=file", content=self.body).status_code, 403
        )

    def test_upload_and_export(self):
        rec = self.app.state.recorder
        rec.meta["started_at"] = "2026-12-18T10:00:00.000+03:00"
        with (
            mock.patch.object(exports, "save_audio") as saved,
            mock.patch.object(exports, "save"),
        ):
            r = self.post("source=file&name=Kayit.m4a&start_ms=5", "audio/x-m4a")
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()["file"], "audio_1.m4a")
            self.assertIsNone(r.json()["start_ms"])
            saved.assert_called_once()
            self.assertEqual(self.post("source=mic", "text/plain").status_code, 409)
            self.assertEqual(self.post("source=mic", body=b"x").status_code, 400)
            self.assertEqual(self.post("source=other").status_code, 422)
        r = self.client.get("/api/export/ai", headers=self.key)
        self.assertEqual(r.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            self.assertEqual(z.read("audio_1.m4a"), self.body)
            summary = json.loads(z.read("ai_summary.json"))
            self.assertEqual(summary["audio"][0]["original_name"], "Kayit.m4a")

    def test_mic_clip_stays_with_its_session_and_is_saved_while_live(self):
        rec = self.app.state.recorder
        rec.state = "live"
        rec.meta["started_at"] = "2026-12-18T10:00:00.000+03:00"
        session_id = rec.meta["session_id"]
        with (
            mock.patch.object(exports, "save_audio") as saved,
            mock.patch.object(exports, "save") as persist,
        ):
            late = self.post("source=mic&session_id=old-session&start_ms=0")
            self.assertEqual(late.status_code, 409)
            saved.assert_not_called()
            self.assertFalse(rec.clips)
            result = self.post(f"source=mic&session_id={session_id}&start_ms=0")
            self.assertEqual(result.status_code, 200)
            saved.assert_called_once_with(session_id, "audio_1.m4a", self.body)
            persist.assert_called_once()
            self.assertEqual(persist.call_args.args[0]["audio"], [result.json()])
        packet = self.client.get("/api/export/ai", headers=self.key)
        with zipfile.ZipFile(io.BytesIO(packet.content)) as z:
            self.assertEqual(z.read("audio_1.m4a"), self.body)
            clip = json.loads(z.read("ai_summary.json"))["audio"][0]
            self.assertEqual(clip["start_ms"], 0)
            self.assertEqual(clip["sync"], {"method": "mac_clock"})

    def test_rpm_series_and_sync(self):
        rec = self.app.state.recorder
        rec.meta["started_at"] = "2026-12-18T10:00:00.000+03:00"
        rec.start_ns -= 60 * 10**9
        rec.data["telemetry"] = [
            dict(raw={"rpm": dict(t_ms=t, value=800 + t / 100)}) for t in (1230, 1290, 1540)
        ] + [dict(raw={"rpm": dict(t_ms=1600, value=None)})]
        r = self.client.get("/api/rpm", headers=self.key).json()
        self.assertEqual(r, dict(bin_ms=100, start_ms=1200, values=[812.9, None, None, 815.4]))
        with mock.patch.object(exports, "save_audio"), mock.patch.object(exports, "save"):
            info = self.post("source=file&start_ms=-4000&sync_r=0.81").json()
            self.assertEqual(info["start_ms"], -4000)
            self.assertEqual(info["sync"], dict(method="loudness_rpm_correlation", r=0.81))
            # Without a correlation a file has no trusted start.
            self.assertIsNone(self.post("source=file&start_ms=100").json()["start_ms"])
            mic = self.post("source=mic&start_ms=100", "audio/webm;codecs=opus").json()
            self.assertEqual((mic["start_ms"], mic["sync"]), (100, dict(method="mac_clock")))
            self.assertEqual(self.post("source=file&sync_r=2").status_code, 422)


if __name__ == "__main__":
    unittest.main()
