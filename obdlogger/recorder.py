"""Single-owner acquisition loop. Web clients never issue adapter commands."""

import asyncio
import contextlib
import copy
import datetime as dt
import time
from collections import deque

from . import analysis, exports, snapshot
from . import protocol as p
from .elm import Elm
from .links import BAUDS, Discovery, LinkError

SLOW = ("0105", "010F", "012C", "012D", "0104", "0142", "ATRV")
AUDIO_TYPES = {
    "audio/webm": "webm",
    "audio/ogg": "ogg",
    "audio/mp4": "m4a",
    "audio/x-m4a": "m4a",
    "audio/m4a": "m4a",
    "audio/aac": "aac",
    "audio/mpeg": "mp3",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/wave": "wav",
    "video/mp4": "mp4",
    "video/quicktime": "mov",
}
MAX_CLIPS = 6


def now():
    return dt.datetime.now().astimezone().isoformat(timespec="milliseconds")


def new_session(vehicle=None):
    return dict(
        meta=dict(
            session_id=dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f"),
            vehicle=vehicle,
            started_at=None,
            ended_at=None,
            connection_type=None,
            elm_version=None,
            protocol=None,
            protocol_number=None,
            start_voltage=None,
            end_voltage=None,
            sampling_hz=None,
            rail_pid=None,
            clock="monotonic_reply_ms",
        ),
        dtcs=dict.fromkeys(p.DTC.values()),
        supported_mode01_pids=[],
        telemetry=[],
        transient_summary=[],
        guided_tests=[],
        initialization=[],
        marelli_6f3_snapshot=snapshot.empty_snapshot(),
        previous_snapshots=[],
        audio=[],
        events=[],
    )


def rates(rows):
    if len(rows) < 2:
        return {}
    elapsed = (rows[-1]["t_ms"] - rows[0]["t_ms"]) / 1000
    if elapsed <= 0:
        return {}
    return {
        name: round(sum(row[name] is not None for row in rows[1:]) / elapsed, 2)
        for name in p.FIELDS
    }


class Recorder:
    def __init__(self, vehicle=None):
        self.vehicle = vehicle
        self.discovery = Discovery()
        self.save_lock = asyncio.Lock()
        self.job = None
        self.scanning = False
        self.state = "offline"
        self.fresh()

    def fresh(self):
        self.data = new_session(self.vehicle)
        self.meta = self.data["meta"]
        self.start_ns = time.monotonic_ns()
        self.finish = None
        self.last = {}
        self.gate = None
        self.pending = None
        self.abort = False
        self.stopping = False
        self.progress = None
        self.error = None
        self.hz = {}
        self.elm = None
        self.recent = deque()
        self.counts = dict.fromkeys(p.FIELDS, 0)
        self.active_ms = 0
        self.cycle = 0
        self.last_rpm_ms = None
        self.clips = []

    def clock(self):
        return (time.monotonic_ns() - self.start_ns) // 1_000_000

    def event(self, msg):
        self.data["events"].append(dict(t_ms=self.clock(), message=msg))

    def start(self, mode, device, focus):
        if self.scanning or (self.job and not self.job.done()):
            raise ValueError("Bir cihaz işlemi zaten devam ediyor.")
        if mode == "ble" and device not in self.discovery.devices:
            raise ValueError("Önce BLE cihazı tarayıp seçin.")
        self.fresh()
        self.state = "connecting"
        self.meta.update(connection_type=mode, started_at=now(), focus=focus)
        self.job = asyncio.create_task(self.run(mode, device))

    def action(self, kind, advanced=False):
        if kind == "disconnect" and self.job and not self.job.done():
            self.stopping = True
            self.abort = True
            return
        if kind == "cancel" and self.state in ("guided", "snapshot"):
            self.abort = True
            return
        if self.state != "live" or self.stopping:
            raise ValueError("Önce bağlantı kurun veya işlemin bitmesini bekleyin.")
        if kind == "guided" or kind == "snapshot":
            self.state = kind
            self.pending = (kind, advanced)
            self.error = None
            self.abort = False
        else:
            raise ValueError("Bu işlem şu anda kullanılamıyor.")

    async def setup(self, mode, device):
        for baud in BAUDS if mode == "serial" else (None,):
            if self.stopping:
                return
            link = await self.discovery.open(mode, device, baud)
            self.elm = Elm(link, self.clock, self.data["initialization"])
            try:
                await self.elm.reset()
                self.meta.update(baud=baud, gatt=getattr(link, "gatt", None))
                break
            except Exception as exc:
                if baud != BAUDS[0]:
                    raise
                self.event(f"{baud} baud · {exc}")
                await link.close()
        if self.stopping:
            return
        await self.elm.initialize(self.meta)
        self.data["supported_mode01_pids"] = sorted(self.elm.declared)
        for cmd in ("03", "07"):
            self.data["dtcs"][p.DTC[cmd]] = await self.elm.query(
                cmd, log=self.data["initialization"]
            )
        self.state = "live"
        self.event("Bağlantı kuruldu.")

    def tick(self):
        offset = self.clock() - self.gate["start_ms"] if self.gate else None
        return offset, analysis.phase(offset)

    def note_progress(self, current, total, cmd, pending):
        self.progress = dict(current=current, total=total, command=cmd, pending=pending)

    async def deep_scan(self, advanced):
        prev = self.data["marelli_6f3_snapshot"]
        if prev["status"]:
            self.data["previous_snapshots"].append(prev)
        snap = snapshot.empty_snapshot()
        snap["advanced"] = advanced
        self.data["marelli_6f3_snapshot"] = snap
        self.progress = None
        self.last.clear()
        self.recent.clear()
        self.hz = {}
        self.event("Marelli taraması başladı.")
        await snapshot.scan(
            self.elm,
            snap,
            self.data["dtcs"],
            self.meta,
            lambda: self.abort or self.stopping,
            self.note_progress,
        )
        self.data["supported_mode01_pids"] = sorted(self.elm.declared)
        self.error = snap.get("error")
        self.event("Marelli · " + snap["status"])
        await self.end_voltage()
        self.progress = None
        self.state = "live"
        self.abort = False
        await self.persist()

    async def begin_test(self):
        check = await self.elm.query("010C", log=self.data["events"])
        if check["value"] is None or not 550 <= check["value"] <= 1100:
            self.state = "live"
            self.error = "Başlangıç için motorun rölantide olduğu doğrulanmalı."
            return
        if "0D" in self.elm.declared:
            speed = await self.elm.query("010D", log=self.data["events"])
            if speed["value"] != 0:
                self.state = "live"
                self.error = "Araç hareketsiz olmalı. Hız değeri doğrulanamadı."
                return
        self.last_rpm_ms = check["t_ms"]
        self.gate = dict(
            id=len(self.data["guided_tests"]) + 1,
            start_ms=self.clock(),
            row_start=len(self.data["telemetry"]),
            status="running",
            phases=[dict(offset_ms=s * 1000, phase=key) for s, key, _ in analysis.PHASES],
        )
        self.data["guided_tests"].append(self.gate)
        self.event("Güdümlü test başladı.")

    def end_test(self, cancel):
        test = self.gate
        self.gate = None
        rows = self.data["telemetry"][test["row_start"] :]
        test.update(
            status="cancelled" if cancel else "complete",
            end_ms=self.clock(),
            sampling_hz_by_field=rates(rows),
        )
        if not cancel:
            test["summary"] = analysis.summary(rows)
            self.data["transient_summary"] = test["summary"]
        self.event("Test iptal edildi." if cancel else "Güdümlü test tamamlandı.")
        self.state = "live"
        self.abort = False

    def plan(self):
        core = ["010C", self.elm.rail]
        if self.meta["focus"] and self.gate:
            ms, _ = self.tick()
            if (25000 <= ms < 27000 or 38000 <= ms < 40000) and self.elm.rail:
                return [q for q in core if self.elm.available(q)]
        if not self.meta["focus"]:
            core += ["010B", "0110"]
        else:
            if self.cycle % 4 == 0:
                core.append("010B")
            if self.cycle % 4 == 2:
                core.append("0110")
        slot = self.cycle % 10
        if slot < len(SLOW):
            core.append(SLOW[slot])
        return [q for q in core if q and self.elm.available(q)]

    async def sample(self):
        plan = self.plan()
        if (
            "010C" not in plan
            and not self.elm.rail
            and not self.elm.available("010B")
            and not self.elm.available("0110")
        ):
            raise RuntimeError("Çekirdek PID desteği bulunamadı.")
        began = self.clock()
        row = dict.fromkeys(p.FIELDS)
        row.update(raw={}, test_id=self.gate["id"] if self.gate else None)
        try:
            for q in plan:
                if self.stopping or self.abort:
                    break
                if self.gate and self.tick()[0] >= analysis.DURATION:
                    break
                key = "volt" if q == "ATRV" else p.SENSORS[q][0]
                items = []
                try:
                    await self.elm.query(q, short=True, log=items)
                finally:
                    if items:
                        r = items[0]
                        r["phase"] = analysis.phase(
                            r["t_ms"] - self.gate["start_ms"] if self.gate else None
                        )
                        row[key] = r["value"]
                        row["raw"][key] = r
                        if row[key] is not None:
                            self.counts[key] += 1
                            if key == "rpm":
                                self.last_rpm_ms = r["t_ms"]
                        self.last[key] = r
        finally:
            self.cycle += 1
            if row["raw"]:
                first = next(iter(row["raw"].values()))
                row.update(t_ms=first["t_ms"], phase=first["phase"])
                self.data["telemetry"].append(row)
                self.recent.append(row)
                while self.recent and row["t_ms"] - self.recent[0]["t_ms"] > 5000:
                    self.recent.popleft()
                if self.cycle % 4 == 0:
                    self.hz = rates(list(self.recent))
                self.active_ms += self.clock() - began
                if self.active_ms > 0:
                    by = {
                        k: round(1000 * v / self.active_ms, 2) for k, v in self.counts.items()
                    }
                    self.meta.update(sampling_hz=by["rpm"], sampling_hz_by_field=by)
        if self.gate and self.clock() - self.last_rpm_ms > 2000:
            self.error = "Devir ölçümü kesildi. Gazı bırakın. Test durduruldu."
            self.abort = True
        if not plan:
            await asyncio.sleep(0.02)

    def rpm_series(self, bin_ms=100):
        bins = {}
        for row in self.data["telemetry"]:
            item = row["raw"].get("rpm")
            if item and item["value"] is not None:
                bins[item["t_ms"] // bin_ms] = item["value"]
        if not bins:
            return dict(bin_ms=bin_ms, start_ms=0, values=[])
        lo, hi = min(bins), max(bins)
        return dict(
            bin_ms=bin_ms,
            start_ms=lo * bin_ms,
            values=[bins.get(i) for i in range(lo, hi + 1)],
        )

    async def add_audio(self, content, mime, source, start_ms, original, sync=None):
        mime = mime.split(";")[0].strip().lower()
        if mime not in AUDIO_TYPES:
            raise ValueError("Desteklenmeyen ses biçimi. m4a, mp3, wav, webm veya ogg seçin.")
        if not self.meta["started_at"]:
            raise ValueError("Önce bir kayıt oturumu açın.")
        if len(self.clips) >= MAX_CLIPS:
            raise ValueError("Bu oturuma en fazla altı ses kaydı eklenebilir.")
        # A phone recording may start before the adapter connects.
        if start_ms is not None and not -3_600_000 <= start_ms <= self.clock() + 1000:
            start_ms = sync = None
        name = f"audio_{len(self.clips) + 1}.{AUDIO_TYPES[mime]}"
        info = dict(
            file=name,
            source=source,
            mime=mime,
            bytes=len(content),
            start_ms=start_ms,
            sync=sync if start_ms is not None else None,
            original_name=original[:120] if original else None,
            added_ms=self.clock(),
        )
        self.clips.append(dict(file=name, content=content))
        self.data["audio"].append(info)
        self.event(f"Ses kaydı eklendi · {name}")
        session = self.meta["session_id"]
        try:
            await asyncio.to_thread(exports.save_audio, session, name, content)
        except Exception as exc:
            if session == self.meta["session_id"]:
                self.event("Ses dosyası diske yazılamadı. " + str(exc))
        # MediaRecorder finishes after end_test. Persist the new timing metadata
        # even if the driver keeps logging live samples after the test.
        if session == self.meta["session_id"]:
            await self.persist()
        return info

    async def end_voltage(self):
        end = await self.elm.query("ATRV", log=self.data["events"])
        self.meta.update(end_voltage=end["value"], end_voltage_response=end)

    def latest(self):
        return {k: self.last.get(k, {"value": None, "raw_response": None}) for k in p.FIELDS}

    def export(self):
        # Completed samples are immutable. Copy only the mutable list structures.
        top = self.data.copy()
        top["latest"] = self.latest()
        top["meta"] = self.meta.copy()
        top["telemetry"] = list(self.data["telemetry"])
        for k, v in self.data.items():
            if k not in ("telemetry", "meta"):
                top[k] = copy.deepcopy(v)
        return top

    async def persist(self):
        # Audio uploads and OBD callbacks write the same temporary filenames.
        async with self.save_lock:
            try:
                await asyncio.to_thread(exports.save, self.export())
            except Exception as exc:
                self.error = "Yerel kayıt yazılamadı. Tarayıcıdan indirin. " + str(exc)
                self.event(self.error)

    async def run(self, mode, device):
        try:
            await self.setup(mode, device)
            while not self.stopping:
                if self.pending:
                    kind, advanced = self.pending
                    self.pending = None
                    if self.abort:
                        self.state = "live"
                        self.abort = False
                        continue
                    if kind == "snapshot":
                        await self.deep_scan(advanced)
                        continue
                    await self.begin_test()
                if self.gate and (self.abort or self.tick()[0] >= analysis.DURATION):
                    self.end_test(self.abort)
                    await self.end_voltage()
                    await self.persist()
                    continue
                await self.sample()
            if self.elm and not self.elm.link.broken and self.meta.get("ecu_source"):
                await self.end_voltage()
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__
            self.event(self.error)
            if isinstance(exc, LinkError):
                self.meta.update(
                    end_voltage=None,
                    end_voltage_response=dict(value=None, raw_response=exc.raw, error=str(exc)),
                )
        finally:
            if self.gate:
                self.end_test(True)
            self.state = "closing"
            self.meta.update(ended_at=now())
            self.finish = self.clock()
            self.last.clear()
            self.hz = {}
            if self.elm:
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(self.elm.link.close(), 4)
            await self.persist()
            self.state = "offline"
            self.stopping = False

    def status(self, cursor):
        elapsed, phase = self.tick()
        rows = self.data["telemetry"]
        snap = self.data["marelli_6f3_snapshot"]
        points = []
        for row in rows[max(cursor, len(rows) - 1500) :]:
            points.append(
                {
                    k: [r["t_ms"], r["value"]]
                    for k, r in row["raw"].items()
                    if k
                    in (
                        "rpm",
                        "rail_bar",
                        "map_kpa",
                        "maf_gps",
                        "egr_cmd_pct",
                        "egr_err_pct",
                    )
                }
            )
        clock = (
            self.finish
            if self.finish is not None
            else self.clock()
            if self.meta["started_at"]
            else 0
        )
        last = self.latest()
        return dict(
            state=self.state,
            stopping=self.stopping,
            aborting=self.abort,
            last_rpm_ms=self.last_rpm_ms,
            test_status=self.data["guided_tests"][-1]["status"]
            if self.data["guided_tests"]
            else None,
            error=self.error,
            meta=self.meta,
            elapsed=elapsed,
            phase=phase,
            clock=clock,
            latest=last,
            hz=self.hz,
            count=len(rows),
            points=points,
            summary=self.data["transient_summary"],
            dtcs=self.data["dtcs"],
            pids=self.data["supported_mode01_pids"],
            progress=self.progress,
            advanced=(self.pending[1] if self.pending else snap["advanced"])
            if self.state == "snapshot"
            else False,
            snapshot_last=(snap["reads"][-1] if snap["reads"] else None),
            last_adapter_response=(
                self.data["initialization"][-1] if self.data["initialization"] else None
            ),
            snapshot_status=snap["status"],
            positives=len(snap["positive_mode21_blocks"]) + len(snap["positive_mode22_dids"]),
            last_event=self.data["events"][-1] if self.data["events"] else None,
            audio=len(self.data["audio"]),
        )
