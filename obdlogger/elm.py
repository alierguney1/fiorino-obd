"""One command in flight. Never retry a transaction without its ELM prompt."""

import time

from . import protocol as p
from .links import LinkError


class Elm:
    def __init__(self, link, clock, log):
        self.link = link
        self.clock = clock
        self.log = log
        self.physical = self.advanced = False
        self.source = None
        self.fast = set()
        self.declared = set()
        self.masks = set()
        self.can = False
        self.rail = None

    async def query(self, cmd, *, reply_timeout=3, short=False, log=None):
        wire = cmd + "1" if short and cmd in self.fast else cmd
        entry = dict(command=wire, raw_response=None, payload_hex=None, value=None, error=None)
        start = time.monotonic()
        try:
            raw = await self.link.request(
                wire,
                advanced=self.advanced,
                physical=self.physical,
                reply_timeout=reply_timeout,
            )
            entry["raw_response"] = raw
        except LinkError as exc:
            entry.update(error=str(exc), raw_response=exc.raw)
            raise
        finally:
            entry.update(
                t_ms=self.clock(),
                duration_ms=round(1000 * (time.monotonic() - start), 2),
            )
            if log is not None:
                log.append(entry)
        if cmd.startswith("AT"):
            answer = " ".join(p.clean(raw, cmd))
            if cmd == "ATRV":
                entry["value"] = p.voltage(raw)
            elif answer and answer.upper() not in ("?", "NO DATA", "ERROR", "STOPPED"):
                entry["value"] = answer
            if entry["value"] is None:
                entry["error"] = "invalid_at_response"
            return entry
        result = p.parse(raw, cmd, p.ECU if self.physical else self.source)
        entry.update(error=result.error, nrc=result.nrc, source=result.source)
        if result.payload is not None:
            entry["payload_hex"] = result.payload.hex().upper()
            if cmd in p.SENSORS:
                entry["value"] = p.value(cmd, result.payload)
                if self.can and not self.physical and not short and result.single:
                    self.fast.add(cmd)
            elif cmd in ("03", "07", "0A"):
                entry["value"] = p.codes(result.payload, self.can or self.physical)
            else:
                entry["value"] = entry["payload_hex"]
        if wire != cmd and (result.error or not result.single):
            self.fast.discard(cmd)
        return entry

    async def config(self, cmd, log):
        r = await self.query(cmd, log=log)
        if r["value"] != "OK":
            raise RuntimeError(f"{cmd} onaylanmadı. İşlem durduruldu.")

    async def reset(self):
        if not (await self.query("ATZ", reply_timeout=5, log=self.log))["value"]:
            raise RuntimeError("ELM sıfırlama yanıtı alınamadı.")
        for cmd in p.RESET:
            await self.config(cmd, self.log)

    async def initialize(self, meta, *, restoring=False):
        self.source = None
        self.fast.clear()
        self.masks.clear()
        self.declared.clear()
        self.can = False
        self.rail = None
        rv = await self.query("ATRV", log=self.log)
        ati = await self.query("ATI", log=self.log)
        if not restoring:
            meta.update(
                start_voltage=rv["value"],
                elm_version=ati["value"],
                start_voltage_response=rv,
            )
        for sp in p.PROTOCOLS:
            r = await self.query(sp, log=self.log)
            if r["value"] != "OK":
                continue
            first = await self.query(
                "0100", reply_timeout=18 if sp == "ATSP0" else 7, log=self.log
            )
            if first["payload_hex"]:
                self.source = first["source"]
                break
        dp = await self.query("ATDP", log=self.log)
        dpn = await self.query("ATDPN", log=self.log)
        meta.update(protocol=dp["value"], protocol_number=dpn["value"])
        if not self.source:
            raise RuntimeError(
                "0100 için geçerli ECU yanıtı yok. Kontağı ve adaptörü kontrol edin."
            )
        self.can = len(self.source) in (3, 8)
        if restoring and self.source != meta["ecu_source"]:
            raise RuntimeError("Tarama sonrası ECU adresi değişti. Yeni oturum açın.")
        meta["ecu_source"] = self.source
        for cmd in p.MASKS:
            if cmd > "0140" and cmd[2:] not in self.declared:
                break
            r = first if cmd == "0100" else await self.query(cmd, log=self.log)
            if r["payload_hex"]:
                self.masks.add(cmd)
                self.declared.update(p.supported(cmd, bytes.fromhex(r["payload_hex"])))
        # Calibrate the response count before enabling the suffix.
        for cmd in p.SENSORS:
            if (cmd == "0122" and self.rail) or not self.available(cmd):
                continue
            probe = await self.query(cmd, log=self.log)
            if cmd in ("0123", "0122") and probe["value"] is not None:
                self.rail = cmd
        if not self.rail:
            self.rail = next((q for q in ("0123", "0122") if self.available(q)), None)
        if restoring and self.rail != meta["rail_pid"]:
            raise RuntimeError("Rail PID değişti. Ölçümleri ayrı tutmak için yeniden bağlanın.")
        meta["rail_pid"] = self.rail
        meta["rail_reference"] = {"0123": "gauge", "0122": "manifold_relative"}.get(self.rail)
        meta["single_frame_pids"] = sorted(self.fast)

    def available(self, cmd):
        if cmd == "ATRV":
            return True
        base = (int(cmd[2:], 16) - 1) // 32 * 32
        return f"01{base:02X}" not in self.masks or cmd[2:] in self.declared
