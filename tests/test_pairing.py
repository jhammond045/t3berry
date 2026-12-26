import asyncio
import struct
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import asyncssh

from gateway import access, server
from gateway.__main__ import validate


class Pairing(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(access, "HOME", Path(home)))

    def test_codes(self):
        code = access.issue()
        self.assertIsNone(access.enroll(code + ":123"))
        with patch.object(time, "time", return_value=time.time() + 301):
            self.assertIsNone(access.enroll(code + ":123456"))
        new = access.issue()
        self.assertIsNone(access.enroll(code + ":123456"))
        bad = "000000000" if new != "000000000" else "111111111"
        for _ in range(5):
            self.assertIsNone(access.enroll(bad + ":123456"))
        self.assertIsNone(access.enroll(new + ":123456"))

    def test_replay_and_lockout(self):
        password = access.issue() + ":031468"
        device, token = access.enroll(password)
        self.assertIsNone(access.enroll(password))
        self.assertTrue(access.verify(device, token + ":031468"))
        for _ in range(5):
            self.assertFalse(access.verify(device, token + ":999999"))
        self.assertFalse(access.verify(device, token + ":031468"))
        with patch.object(time, "time", return_value=time.time() + 305):
            self.assertTrue(access.verify(device, token + ":031468"))
        self.assertEqual(access.revoke(device), 1)
        self.assertFalse(access.verify(device, token + ":031468"))

    def test_scope(self):
        for bind, machines in [
            ("0.0.0.0", []),
            ("203.0.113.1", []),
            ("10.1.2.3", ["-v"]),
            ("10.1.2.3", ["bad host"]),
        ]:
            with self.assertRaises(ValueError):
                validate(dict(bind=bind, port=8799, machines=machines))

    async def test_revoke_active_connection(self):
        key = asyncssh.generate_private_key("ssh-ed25519")
        device, token = access.enroll(access.issue() + ":102938")
        async with await asyncssh.listen(
            "127.0.0.1",
            0,
            server_factory=server.Server,
            server_host_keys=[key],
            process_factory=server.session,
            encoding=None,
            allow_pty=False,
        ) as listener:
            async with asyncssh.connect(
                "127.0.0.1",
                listener.get_port(),
                username=device,
                password=token + ":102938",
                known_hosts=([key.convert_to_public()], [], []),
                client_keys=[],
                agent_path=None,
                encoding=None,
            ) as conn:
                p = await conn.create_process("t3berry-v1")
                packet = b"machines\t\t\t0\n"
                frame = struct.pack(">I", len(packet)) + packet
                p.stdin.write(frame)
                size = struct.unpack(">I", await p.stdout.readexactly(4))[0]
                self.assertIn(b"local", await p.stdout.readexactly(size))
                access.revoke(device)
                p.stdin.write(frame)
                self.assertEqual(await asyncio.wait_for(p.stdout.read(1), 3), b"")
