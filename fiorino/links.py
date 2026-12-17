"""ELM transports. The only public transaction takes an allowlisted string."""

import asyncio
import contextlib
import glob
import re

from .protocol import encode

WIFI = ("192.168.0.10", 35000)
BAUDS = (38400, 115200)
NAME = re.compile(
    "jfind|jf327|obd|vlink|v-link|icar|viecar|vgate|elm|spp|veepeak|carista|konnwei",
    re.IGNORECASE,
)
BLE_PROFILES = (
    ("18f0", "2af0", "2af1"),
    ("fff0", "fff1", "fff2"),
    ("fff0", "fff2", "fff1"),
    ("ffe0", "ffe1", "ffe1"),
    ("ffe0", "ffe1", "ffe2"),
    ("fff0", "fff1", "fff1"),
    ("fff0", "fff1", "fff3"),
    ("ffe0", "ffe2", "ffe1"),
    tuple("6e40000" + n + "-b5a3-f393-e0a9-e50e24dcca9e" for n in "132"),
)


def short(uuid):
    u = uuid.lower()
    return u[4:8] if u.startswith("0000") and u[8:] == "-0000-1000-8000-00805f9b34fb" else u


def pair(services):
    by_id = {short(s.uuid): s for s in services}
    for service, rx, tx in BLE_PROFILES:
        if service not in by_id:
            continue
        chars = {short(c.uuid): c for c in by_id[service].characteristics}
        if rx not in chars or tx not in chars:
            continue
        if set(chars[rx].properties) & {"notify", "indicate"} and set(chars[tx].properties) & {
            "write",
            "write-without-response",
        }:
            return chars[rx], chars[tx]
    raise RuntimeError("Uyumlu ELM327 GATT bildirim/yazma çifti bulunamadı.")


def ports():
    return sorted(
        (
            p
            for p in glob.glob("/dev/cu.*")
            if not any(
                k in p.lower()
                for k in (
                    "incoming-port",
                    "debug-console",
                    "wlan-debug",
                    "bluetooth-modem",
                )
            )
        ),
        key=lambda p: (not bool(NAME.search(p)), p),
    )


class Discovery:
    def __init__(self):
        self.devices = {}

    async def scan(self, mode):
        if mode == "serial":
            return [{"id": p, "name": p} for p in ports()]
        if mode == "wifi":
            try:
                _, w = await asyncio.wait_for(asyncio.open_connection(*WIFI), 2)
                w.close()
                await w.wait_closed()
                return [{"id": "wifi", "name": "192.168.0.10:35000"}]
            except OSError:
                return []
        from bleak import BleakScanner

        found = await BleakScanner.discover(timeout=5, return_adv=True)
        self.devices = {a: d for a, (d, _) in found.items()}
        results = []
        for addr, (dev, adv) in found.items():
            label = adv.local_name or dev.name or "Adsız BLE"
            detected = any(short(u) == p[0] for u in adv.service_uuids for p in BLE_PROFILES)
            results.append(
                {
                    "id": addr,
                    "name": f"{label} · {addr[-6:]} · {adv.rssi} dBm",
                    "likely": detected or bool(NAME.search(label)),
                }
            )
        return sorted(
            results,
            key=lambda d: (
                not re.search("jf327|jfind", d["name"], re.IGNORECASE),
                not d["likely"],
            ),
        )

    async def open(self, mode, device, baud):
        if mode == "wifi":
            reader, writer = await asyncio.wait_for(asyncio.open_connection(*WIFI), 5)
            return TCP(reader, writer)
        if mode == "serial":
            if device not in ports() or baud not in BAUDS:
                raise ValueError("Seri port bulunamadı. Yeniden tarayın.")
            import serial

            port = await asyncio.to_thread(
                serial.Serial,
                device,
                baud,
                timeout=0.08,
                write_timeout=2,
                exclusive=True,
            )
            port.reset_input_buffer()
            return Serial(port)
        if mode != "ble" or device not in self.devices:
            raise ValueError("Listeden bir BLE adaptörü seçin.")
        from bleak import BleakClient

        queue = asyncio.Queue(maxsize=512)

        def enqueue(data):
            if queue.full():
                while not queue.empty():
                    queue.get_nowait()
                data = b""
            queue.put_nowait(data)

        client = BleakClient(self.devices[device], disconnected_callback=lambda _: enqueue(b""))
        try:
            async with asyncio.timeout(17):
                await client.connect()
                rx, tx = pair(client.services)
                await client.start_notify(rx, lambda _, data: enqueue(bytes(data)))
                link = BLE(client, tx, queue)
                link.gatt = {
                    "service": rx.service_uuid,
                    "notify": rx.uuid,
                    "write": tx.uuid,
                }
                return link
        except BaseException:
            with contextlib.suppress(Exception):
                await client.disconnect()
            raise


class LinkError(ConnectionError):
    def __init__(self, message, raw=None):
        self.raw = raw
        super().__init__(message)


class Link:
    broken = False

    async def request(self, cmd, *, physical=False, advanced=False, reply_timeout=3):
        wire = encode(cmd, physical=physical, advanced=advanced)
        if self.broken:
            raise LinkError("ELM bağlantısı kapalı.")
        data = bytearray()
        try:
            async with asyncio.timeout(reply_timeout):
                await self._send(wire)
                if cmd == "ATZ":
                    await asyncio.sleep(1)
                while b">" not in data:
                    chunk = await self._read()
                    if chunk is None:
                        continue
                    if not chunk:
                        raise ConnectionError("Adaptör bağlantısı kesildi.")
                    data.extend(chunk)
                    if len(data) > 65536:
                        raise ConnectionError("ELM yanıtı aşırı uzun.")
                before, _, after = data.partition(b">")
                if after.strip():
                    raise ConnectionError("ELM yanıtları karıştı.")
                return before.decode("ascii", errors="replace")
        except Exception as exc:
            # No new request after a missing prompt. Late bytes could be misattributed.
            self.broken = True
            message = "ELM yanıt süresi doldu." if isinstance(exc, TimeoutError) else str(exc)
            raise LinkError(message, data.decode("ascii", errors="replace") or None) from exc


class TCP(Link):
    def __init__(self, reader, writer):
        self.reader, self.writer = reader, writer

    async def _send(self, wire):
        self.writer.write(wire)
        await self.writer.drain()

    async def _read(self):
        return await self.reader.read(2048)

    async def close(self):
        self.writer.close()
        await self.writer.wait_closed()


class Serial(Link):
    def __init__(self, port):
        self.port = port

    async def _send(self, wire):
        if await asyncio.to_thread(self.port.write, wire) != len(wire):
            raise ConnectionError("Eksik seri port yazımı.")

    async def _read(self):
        return await asyncio.to_thread(self.port.read_until, b">", 4096) or None

    async def close(self):
        await asyncio.to_thread(self.port.close)


class BLE(Link):
    def __init__(self, client, tx, queue):
        self.client, self.tx, self.queue = client, tx, queue

    async def _send(self, wire):
        await self.client.write_gatt_char(
            self.tx, wire, response="write-without-response" not in self.tx.properties
        )

    async def _read(self):
        return await self.queue.get()

    async def close(self):
        await self.client.disconnect()
