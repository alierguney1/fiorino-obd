"""Physical 29-bit readout with deadline-based positive block rechecks."""

import asyncio
import heapq
import time

from . import protocol as p


class Interrupted(Exception):
    pass


def empty_snapshot():
    return dict(
        ecu_ids={},
        positive_mode21_blocks={},
        positive_mode22_dids={},
        reads=[],
        session=[],
        adapter=[],
        status=None,
        advanced=False,
    )


async def scan(elm, snap, dtcs, meta, cancel, progress):
    log = snap["adapter"]
    active = False
    started = False
    elm.physical = True
    elm.advanced = snap["advanced"]
    snap.update(status="running", start_ms=elm.clock())

    def check():
        if cancel():
            raise Interrupted()

    async def read(cmd, records):
        check()
        return await elm.query(cmd, log=records)

    async def guard():
        rpm = await read("010C", log)
        if rpm["value"] is None or not 550 <= rpm["value"] <= 1100:
            raise RuntimeError("Motor rölantisi doğrulanamadı. Tarama durduruldu.")
        if "0D" in elm.declared:
            speed = await read("010D", log)
            if speed["value"] != 0:
                raise RuntimeError("Araç hareketsiz değil veya hız doğrulanamadı.")

    try:
        for cmd in p.PHYSICAL:
            check()
            await elm.config(cmd, log)
        await guard()
        for cmd, name in p.DTC.items():
            if cmd in p.EXTRA and not elm.advanced:
                continue
            dtcs[name] = await read(cmd, snap["reads"])
        for cmd in p.IDENTITY:
            snap["ecu_ids"][cmd] = await read(cmd, snap["reads"])
        if elm.advanced:
            for cmd in p.SESSIONS:
                started = True
                r = await read(cmd, snap["session"])
                if r["payload_hex"]:
                    active = True
                    break
                if r.get("nrc") not in ("11", "12", "31", "7E", "7F"):
                    break
        snap["session_confirmed"] = active
        keep = time.monotonic() + 1.5
        safety = time.monotonic() + 2
        due = []
        index = 0
        no_reply = 0
        while index < len(p.BLOCKS) or due:
            check()
            if active and time.monotonic() >= keep:
                reply = await read("3E00", snap["session"])
                if not reply["payload_hex"]:
                    active = False
                keep = time.monotonic() + 1.5
            if time.monotonic() >= safety:
                await guard()
                safety = time.monotonic() + 2
            if due and due[0][0] <= time.monotonic():
                _, cmd = heapq.heappop(due)
                repeat = True
            elif index < len(p.BLOCKS):
                cmd = p.BLOCKS[index]
                index += 1
                repeat = False
            else:
                await asyncio.sleep(0.025)
                continue
            progress(index, len(p.BLOCKS), cmd, len(due))
            r = await read(cmd, snap["reads"])
            r["sample"] = 2 if repeat else 1
            group = snap[
                "positive_mode21_blocks" if cmd.startswith("21") else "positive_mode22_dids"
            ]
            if repeat:
                group[cmd].append(r)
                a, b = group[cmd]
                r["interval_ms"] = b["t_ms"] - a["t_ms"]
                if b["payload_hex"]:
                    offset = len(p.prefix(cmd))
                    x, y = (bytes.fromhex(item["payload_hex"])[offset:] for item in (a, b))
                    r["changed_byte_offsets"] = [
                        i for i in range(max(len(x), len(y))) if x[i : i + 1] != y[i : i + 1]
                    ]
            elif r["payload_hex"]:
                group[cmd] = [r]
                heapq.heappush(due, (time.monotonic() + 2, cmd))
            no_reply = no_reply + 1 if r["error"] == "invalid_or_incomplete" else 0
            if no_reply >= 5:
                raise RuntimeError("Üst üste beş bozuk CAN yanıtı. Tarama kesildi.")
            if r.get("nrc") in ("21", "78"):
                await asyncio.sleep(0.3)
        snap["status"] = "complete"
    except Interrupted:
        snap["status"] = "cancelled"
    except Exception as exc:
        snap.update(status="failed", error=str(exc))
    finally:
        snap["end_ms"] = elm.clock()
        try:
            if elm.link.broken:
                raise ConnectionError("Bağlantı koptu. Adaptörü yeniden bağlayın.")
            if started:
                await elm.query("1001", log=snap["session"])
            for cmd in p.RESTORE:
                await elm.query(cmd, log=log)
        finally:
            elm.physical = elm.advanced = False
        # Full reset is intentional. ATAR alone doesn't reset the physical TX header.
        await elm.reset()
        await elm.initialize(meta, restoring=True)
        snap["restored"] = True
