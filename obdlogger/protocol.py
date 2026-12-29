"""Strict ELM command vocabulary, ISO-TP decoding and J1979 conversions."""

import re
from dataclasses import dataclass

RESET = ("ATE0", "ATL0", "ATS0", "ATH1", "ATAT1", "ATST19")
PROTOCOLS = ("ATSP7", "ATSP6", "ATSP0")
PHYSICAL = (
    "ATSP7",
    "ATCP18",
    "ATSHDA10F1",
    "ATCRA18DAF110",
    "ATCAF1",
    "ATCFC1",
    "ATFCSH18DA10F1",
    "ATFCSD300000",
    "ATFCSM1",
)
RESTORE = ("ATAR", "ATFCSM0")
ECU = "18DAF110"
IDENTITY = (
    "0902",
    "0904",
    "1A80",
    "1A90",
    "1A91",
    "1A92",
    "1A94",
    "1A97",
    "22F187",
    "22F189",
    "22F190",
    "22F191",
    "22F194",
    "22F195",
)
BLOCKS = tuple(f"21{i:02X}" for i in range(1, 255)) + tuple(
    f"22{i:04X}"
    for lo, hi in (
        (0x1000, 0x1020),
        (0x1200, 0x1230),
        (0x1900, 0x194F),
        (0x2000, 0x2030),
    )
    for i in range(lo, hi + 1)
)
DTC = {
    "03": "active",
    "07": "pending",
    "0A": "permanent",
    "1902FF": "uds",
    "1800FF00": "kwp",
}
SESSIONS = ("1081", "1003", "1001")
EXTRA = frozenset((*SESSIONS, "3E00", "0A", "1902FF", "1800FF00"))

# Name, expected data length and scaling of the unsigned big-endian value.
SENSORS = {
    "010C": ("rpm", 2, lambda n: n / 4),
    "0123": ("rail_bar", 2, lambda n: n / 10),
    "0122": ("rail_bar", 2, lambda n: n * 0.00079),
    "010B": ("map_kpa", 1, int),
    "0110": ("maf_gps", 2, lambda n: n / 100),
    "0105": ("coolant_c", 1, lambda n: n - 40),
    "010F": ("iat_c", 1, lambda n: n - 40),
    "012C": ("egr_cmd_pct", 1, lambda n: n * 100 / 255),
    "012D": ("egr_err_pct", 1, lambda n: (n - 128) * 100 / 128),
    "0104": ("load_pct", 1, lambda n: n * 100 / 255),
    "0142": ("module_volt", 2, lambda n: n / 1000),
    "010D": ("speed_kph", 1, int),
}
FIELDS = tuple(dict.fromkeys([v[0] for v in SENSORS.values()] + ["volt"]))
MASKS = tuple(f"01{i:02X}" for i in range(0, 256, 32))
COMMON = frozenset(
    (
        *RESET,
        *PROTOCOLS,
        "ATZ",
        "ATRV",
        "ATI",
        "ATDP",
        "ATDPN",
        *MASKS,
        *SENSORS,
        "03",
        "07",
        *(q + "1" for q in SENSORS),
    )
)
SPECIAL = frozenset((*PHYSICAL, *RESTORE, *IDENTITY, *BLOCKS))


def encode(command: str, *, physical=False, advanced=False) -> bytes:
    # No sanitising, coercion, passthrough, line endings or free-form AT.
    if type(command) is str and (
        command in COMMON or physical and (command in SPECIAL or advanced and command in EXTRA)
    ):
        return command.encode("ascii") + b"\r"
    raise ValueError("İzin listesi dışındaki komut reddedildi.")


def clean(raw, command):
    return [
        s.strip()
        for s in raw.splitlines()
        if s.strip() and s.strip().upper().replace(" ", "") != command
    ]


def voltage(raw):
    parts = clean(raw, "ATRV")
    if len(parts) == 1 and re.fullmatch(r"\d{1,2}(?:\.\d{1,3})?\s*[Vv]", parts[0]):
        return float(parts[0][:-1])
    return None


def assemble(raw, command):
    """ELM ATH1, ATD0 (default), CAF1. Keep parallel responses separate."""
    messages = []
    pending = {}
    for line in clean(raw, command):
        wire = re.sub(r"\s+", "", line.upper()).removeprefix("SEARCHING...")
        if not re.fullmatch("[A-F0-9]+", wire):
            continue
        if len(wire) % 2 and wire.startswith("7E") and wire[2] in "89ABCDEF":
            addr, frame = wire[:3], bytes.fromhex(wire[3:])
        elif not len(wire) % 2 and wire.startswith("18DAF1") and len(wire) >= 12:
            addr, frame = wire[:8], bytes.fromhex(wire[8:])
        elif (
            not len(wire) % 2
            and len(wire) >= 12
            and wire[:4] in ("486B", "686A", "416B", "616A")
            or (
                not len(wire) % 2
                and len(wire) >= 12
                and wire[0] in "89AB"
                and wire[2:4] == "F1"
            )
        ):
            # ISO 9141 / KWP2000 over K-line, 3-byte header plus checksum.
            b = bytes.fromhex(wire)
            if sum(b[:-1]) % 256 == b[-1]:
                skip = 4 if b[0] & 0xC0 == 0x80 and b[0] & 63 == 0 else 3
                messages.append((wire[4:6], b[skip:-1]))
            continue
        else:
            continue
        if not 2 <= len(frame) <= 8:
            pending.pop(addr, None)
            continue
        kind, idx = divmod(frame[0], 16)
        if kind == 0:
            pending.pop(addr, None)
            if 1 <= idx <= len(frame) - 1:
                messages.append((addr, frame[1 : 1 + idx]))
        elif kind == 1:
            pending.pop(addr, None)
            size = idx * 256 + frame[1]
            if len(frame) == 8 and 7 < size <= 4095:
                pending[addr] = (size, 1, frame[2:])
        elif kind == 2 and addr in pending:
            size, seq, data = pending.pop(addr)
            if idx != seq:
                continue
            data += frame[1:]
            if len(data) >= size:
                messages.append((addr, data[:size]))
            elif len(frame) == 8:
                pending[addr] = (size, (seq + 1) % 16, data)
    return messages


def prefix(query):
    service = int(query[:2], 16)
    tail = query[2:] if service in (1, 9, 0x10, 0x1A, 0x21, 0x22, 0x3E) else ""
    if service == 0x19:
        tail = query[2:4]
    return bytes([service + 64]) + bytes.fromhex(tail)


@dataclass(frozen=True)
class Response:
    payload: bytes | None = None
    source: str | None = None
    error: str | None = None
    nrc: str | None = None
    single: bool = False


def parse(raw, query, source=None):
    want = prefix(query)
    if "NODATA" in "".join(raw.upper().split()):
        return Response(error="no_data")
    messages = assemble(raw, query)
    if source is None:
        # Prefer the engine ECU over any transmission or other responder.
        messages.sort(key=lambda p: p[0] not in (ECU, "7E8", "10"))
    negative = None
    for addr, data in messages:
        if source and addr != source:
            continue
        if data.startswith(want):
            if query in SENSORS and len(data) != len(want) + SENSORS[query][1]:
                continue
            if query in MASKS and len(data) != 6:
                continue
            if query in BLOCKS and len(data) <= len(want):
                continue
            return Response(
                data,
                addr,
                single=len(messages) == 1 and len(data) <= 7 and len(clean(raw, query)) == 1,
            )
        if len(data) >= 3 and data[:2] == bytes([0x7F, int(query[:2], 16)]):
            negative = Response(None, addr, "negative", f"{data[2]:02X}")
    return negative or Response(error="invalid_or_incomplete")


def supported(query, payload):
    if (
        query not in MASKS
        or not payload
        or len(payload) != 6
        or not payload.startswith(prefix(query))
    ):
        return set()
    mask = int.from_bytes(payload[2:], "big")
    base = int(query[2:], 16)
    return {
        f"{base + i:02X}" for i in range(1, 33) if base + i <= 255 and mask & (1 << (32 - i))
    }


def value(query, payload):
    if query not in SENSORS or not payload or not payload.startswith(prefix(query)):
        return None
    _, size, scale = SENSORS[query]
    if len(payload) != size + 2:
        return None
    return round(scale(int.from_bytes(payload[2:], "big")), 6)


def codes(payload, can=True):
    if not payload or payload[0] not in (0x43, 0x47, 0x4A):
        return None
    body = payload[1:]
    if can:
        if not body or len(body) < 1 + 2 * body[0]:
            return None
        body = body[1 : 1 + 2 * body[0]]
    if len(body) % 2:
        return None
    return [
        f"{'PCBU'[a >> 6]}{a >> 4 & 3}{a & 15:X}{b:02X}"
        for a, b in zip(body[::2], body[1::2], strict=True)
        if a or b
    ]
