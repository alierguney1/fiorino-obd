import csv
import io
import json
import unittest
import zipfile

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from obdlogger import analysis
from obdlogger.exports import NAME
from obdlogger.server import create_app


class Window(unittest.TestCase):
    def test_boundary_times(self):
        for start, name, _ in analysis.PHASES:
            self.assertEqual(analysis.phase(start * 1000), name)
            self.assertNotEqual(analysis.phase(start * 1000 - 1), name)
        self.assertEqual(analysis.phase(59999), "idle_final")
        self.assertEqual(analysis.phase(60000), "live")

    def test_missing_samples(self):
        for result in analysis.summary([]):
            for k in (
                "min_rpm",
                "undershoot_rpm",
                "min_rail_bar_during_dip",
                "recovery_time_ms",
            ):
                self.assertIsNone(result[k])


class Disconnected(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(create_app("test-only"))
        self.key = {"X-OBD-Key": "test-only"}

    def test_index_and_scripts(self):
        for path in (
            "/", "/static/app.js", "/static/driver.js", "/static/microphone.js",
            "/static/setup.js",
            "/static/style.css",
        ):
            r = self.client.get(path)
            self.assertEqual(r.status_code, 200)
            self.assertNotIn("test-only", r.text)

    def test_unauthorized(self):
        self.assertEqual(self.client.get("/api/export/json").status_code, 403)
        headers = {**self.key, "Origin": "https://example.org"}
        self.assertEqual(
            self.client.post(
                "/api/action", headers=headers, json={"kind": "disconnect"}
            ).status_code,
            403,
        )
        with self.assertRaises(WebSocketDisconnect), self.client.websocket_connect("/ws"):
            pass

    def test_no_raw_control(self):
        for body in (
            {"kind": "04"},
            {"kind": "snapshot", "command": "04"},
            {"kind": "snapshot", "advanced": "true"},
        ):
            r = self.client.post("/api/action", headers=self.key, json=body)
            self.assertEqual(r.status_code, 422)
        self.assertEqual(
            self.client.post(
                "/api/action", headers=self.key, json={"kind": "guided", "advanced": True}
            ).status_code,
            400,
        )

    def test_no_device(self):
        for body in (
            {"kind": "guided"},
            {"kind": "snapshot"},
            {"kind": "snapshot", "advanced": True},
        ):
            self.assertEqual(
                self.client.post("/api/action", headers=self.key, json=body).status_code, 409
            )
        self.assertEqual(
            self.client.post(
                "/api/connect", headers=self.key, json={"mode": "ble", "device": "missing"}
            ).status_code,
            409,
        )

    def test_socket(self):
        with self.client.websocket_connect("/ws", subprotocols=["obdlogger", "test-only"]) as ws:
            header = ws.receive_json()
            self.assertEqual(len(header["phases"]), 6)
            self.assertEqual(header["duration_ms"], analysis.DURATION)
            data = ws.receive_json()
            self.assertEqual(data["points"], [])
            self.assertFalse(data["advanced"])
            self.assertFalse(data["aborting"])
            self.assertIsNone(data["last_rpm_ms"])
            self.assertIsNone(data["test_status"])
            for entry in data["latest"].values():
                self.assertIsNone(entry["value"])
                self.assertIsNone(entry["raw_response"])

    def test_files(self):
        r = self.client.get("/api/export/zip", headers=self.key)
        self.assertEqual(r.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(r.content)) as archive:
            self.assertIsNone(archive.testzip())
            data = json.loads(archive.read(NAME + ".json"))
            self.assertEqual(data, self.client.get("/api/export/json", headers=self.key).json())
            self.assertEqual(data["telemetry"], [])
            self.assertIsNone(data["latest"]["rpm"]["value"])
            self.assertIsNone(data["meta"]["sampling_hz"])
            content = archive.read(NAME + ".csv")
            self.assertEqual(
                content, self.client.get("/api/export/csv", headers=self.key).content
            )
            rows = list(csv.reader(io.StringIO(content.decode("utf-8-sig"))))
            self.assertEqual(len(rows), 1)
            self.assertIn("rail_bar_t_ms", rows[0])
