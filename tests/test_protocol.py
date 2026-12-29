"""Parser conformance only. No adapter, simulator, or acquisition fixtures."""

import unittest

from obdlogger import protocol as p
from obdlogger.links import NAME, short


class CommandPolicy(unittest.TestCase):
    def test_never_allow_writes_or_injection(self):
        for cmd in (
            "04",
            "0400",
            "27",
            "2701",
            "2E0000",
            "2F",
            "3101",
            "1002",
            "3E80",
            "2100",
            "21FF",
            "221021",
            "221231",
            "221950",
            "222031",
            "ATSH000",
            "ATFCSD310000",
            "010C1\r04",
            "010C\n",
            " 010C",
            "010c",
            "010C\x00",
            "",
            None,
        ):
            with self.subTest(command=cmd), self.assertRaises(ValueError):
                p.encode(cmd, physical=True, advanced=True)

    def test_every_extended_command_needs_both_switches(self):
        for q in ("0A", "1902FF", "1800FF00", "1081", "1001", "1003", "3E00"):
            for flags in ({}, {"physical": True}, {"advanced": True}):
                with self.assertRaises(ValueError):
                    p.encode(q, **flags)
            self.assertEqual(p.encode(q, physical=True, advanced=True), q.encode() + b"\r")

    def test_exact_vocabulary(self):
        for q in p.COMMON | p.SPECIAL | p.EXTRA:
            self.assertTrue(q.isascii() and q.isalnum())
            if not q.startswith("AT"):
                self.assertIn(
                    q[:2],
                    {"01", "03", "07", "09", "1A", "21", "22", "0A", "10", "3E", "18", "19"},
                )
        for q in ("010C1", "01231", "010B1", "01101", "01421"):
            self.assertTrue(p.encode(q).endswith(b"\r"))

    def test_physical_list(self):
        self.assertEqual(len(set(p.BLOCKS)), 465)
        self.assertEqual(p.BLOCKS[253], "21FE")
        for q in p.BLOCKS + p.IDENTITY + ("ATFCSM1",):
            with self.assertRaises(ValueError):
                p.encode(q)
            self.assertEqual(p.encode(q, physical=True), q.encode() + b"\r")

    def test_names_and_uuid(self):
        self.assertTrue(NAME.search("JFIND JF327"))
        self.assertEqual(short("0000FFF0-0000-1000-8000-00805F9B34FB"), "fff0")


class Protocol(unittest.TestCase):
    # ELM327DSK pp. 32, 43–45. Published byte sequences, never fed to recorder.
    def test_rpm(self):
        self.assertEqual(p.value("010C", bytes.fromhex("410C1AF8")), 1726)
        self.assertIsNone(p.value("010C", bytes.fromhex("410C1A")))

    def test_can_11_and_29(self):
        for addr in ("7E8", p.ECU):
            r = p.parse(addr + "04410C1AF8", "010C", addr)
            self.assertTrue(r.single)
            self.assertEqual(r.payload, bytes.fromhex("410C1AF8"))
            self.assertIsNone(p.parse(addr + "04410C1AF8", "010C", "7E9").payload)

    def test_no_reply_and_negative(self):
        for raw in ("NO DATA", "NO DATA\r", "?", "STOPPED", "7E804410C1A", "7F 01 12", "", ">"):
            self.assertIsNone(p.parse(raw, "010C").payload)
        r = p.parse("18DAF110037F2131", "2101", p.ECU)
        self.assertEqual(r.nrc, "31")
        self.assertIsNone(r.payload)

    def test_iso_tp(self):
        lines = ["1014490201314434", "2147503030523535", "2242313233343536"]

        def decode(sequence):
            return p.parse("\r".join(p.ECU + s for s in sequence), "0902", p.ECU).payload

        self.assertEqual(len(decode(lines)), 20)
        self.assertIsNone(decode(lines[:2]))
        self.assertIsNone(decode([lines[0], lines[2], lines[1]]))
        self.assertIsNone(decode([lines[0], lines[1], lines[1], lines[2]]))
        self.assertIsNone(decode([*lines[:2], lines[2][:-2]]))

    def test_other_ecu_cannot_complete_vin(self):
        self.assertIsNone(
            p.parse(
                "7E81014490201314434\r7E92147503030523535\r7E82242313233343536", "0902"
            ).payload
        )

    def test_rail_units_differ(self):
        self.assertAlmostEqual(p.value("0122", bytes.fromhex("4122FFFF")), 51.77265)
        self.assertEqual(p.value("0123", bytes.fromhex("4123FFFF")), 6553.5)
        self.assertIsNone(p.value("0123", bytes.fromhex("4122FFFF")))

    def test_masks(self):
        self.assertEqual(p.supported("0100", bytes.fromhex("410080000001")), {"01", "20"})
        self.assertEqual(p.supported("0120", bytes.fromhex("412020000001")), {"23", "40"})
        self.assertEqual(p.supported("0140", bytes.fromhex("414040000000")), {"42"})

    def test_codes_and_voltage(self):
        self.assertIsNone(p.codes(None))
        self.assertIsNone(p.codes(bytes.fromhex("4301")))
        self.assertEqual(p.codes(bytes.fromhex("4300")), [])
        self.assertIsNone(p.voltage("NO DATA"))
        self.assertIsNone(p.voltage("12.4V\r?"))
        self.assertEqual(p.voltage("ATRV\r14.1V\r"), 14.1)
