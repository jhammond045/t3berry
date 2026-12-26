"""Read-only T3 integration. Runs setup on loopback in an ephemeral directory."""

import asyncio
import os
import signal
import socket
import subprocess
import sys
import tempfile

import asyncssh


async def check(port, code, fingerprint):
    class Client(asyncssh.SSHClient):
        def validate_host_public_key(self, host, addr, port, key):
            return key.get_fingerprint() == fingerprint

    async with asyncssh.connect(
        "127.0.0.1",
        port,
        username="pair",
        password=code + ":012345",
        client_factory=Client,
        known_hosts=([], [], []),
        agent_path=None,
        client_keys=[],
        encoding=None,
    ) as conn:
        proc = await conn.create_process("t3berry-v1")

        async def rpc(action):
            data = (action + "\t\t\t0\n").encode()
            proc.stdin.write(len(data).to_bytes(4, "big") + data)
            n = int.from_bytes(await proc.stdout.readexactly(4), "big")
            values = (await proc.stdout.readexactly(n)).split(b"\0")
            assert values[0] == b"ok"
            return values[1:]

        assert len(await rpc("pair")) == 2
        assert (await rpc("machines"))[0] == b"local"


with tempfile.TemporaryDirectory() as temp:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = dict(
        os.environ, T3BERRY_HOME=temp + "/conf", T3BERRY_INSTALL=temp + "/install"
    )
    cmd = [
        "./t3berry",
        "setup",
        "--bind",
        "127.0.0.1",
        "--port",
        str(port),
        *sys.argv[1:],
    ]
    p = subprocess.Popen(
        cmd,
        env=env,
        stdout=subprocess.PIPE,
        text=True,
        stdin=subprocess.DEVNULL,
        start_new_session=True,
    )
    fingerprint = code = None
    try:
        for line in p.stdout:
            if line.startswith("SHA256:"):
                fingerprint = line.strip()
            if line.startswith("One-use code"):
                code = line.strip().split()[-1]
                break
        assert code and fingerprint
        asyncio.run(check(port, code, fingerprint))
        print("Setup, T3 discovery, host identity and loopback pairing passed.")
    finally:
        if p.poll() is None:
            os.killpg(p.pid, signal.SIGTERM)
        p.wait(timeout=10)
