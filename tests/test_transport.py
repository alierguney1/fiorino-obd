"""Exercise the real async stream with a silent OS socket, no ECU emulator."""

import asyncio
import socket
import unittest

from obdlogger.elm import Elm
from obdlogger.links import TCP, LinkError


class Stream(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        local, self.peer = socket.socketpair()
        self.peer.setblocking(False)
        self.link = TCP(*await asyncio.open_connection(sock=local))

    async def asyncTearDown(self):
        await self.link.close()
        self.peer.close()

    async def test_no_bytes_leave_on_rejection(self):
        for cmd in ("04", "3E00", "010C\r04", "2101", "1003"):
            with self.assertRaises(ValueError):
                await self.link.request(cmd)
        with self.assertRaises(BlockingIOError):
            self.peer.recv(128)

    async def test_timeout_preserves_null_and_stops_stream(self):
        log = []
        elm = Elm(self.link, lambda: int(asyncio.get_running_loop().time() * 1000), log)
        with self.assertRaises(LinkError):
            await elm.query("010C", reply_timeout=0.025, log=log)
        self.assertEqual(self.peer.recv(128), b"010C\r")
        self.assertTrue(self.link.broken)
        self.assertIsNone(log[0]["raw_response"])
        self.assertIsNone(log[0]["value"])
        self.assertIsNone(log[0]["payload_hex"])
        with self.assertRaises(LinkError):
            await self.link.request("010B")
        with self.assertRaises(BlockingIOError):
            self.peer.recv(128)
