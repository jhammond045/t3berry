"""Run an emulator write test against a disposable local server and CLI stub."""

import asyncio
import json
import os
import secrets
import socket
import sys
import tempfile
import threading
from pathlib import Path

import asyncssh
from test_gateway import Worker

from gateway import access, server
from tools import wsbridge

ROOT = Path(__file__).resolve().parent.parent


async def main(tmp, through_bridge):
    conf = tmp / ".config/t3berry"
    conf.mkdir(parents=True)
    access.HOME = conf
    os.environ.update(
        HOME=str(tmp), BERRY_PEER="127.0.0.1", PATH=str(tmp) + ":" + os.environ["PATH"]
    )
    code = access.issue()
    key = asyncssh.generate_private_key("ssh-ed25519")
    secret = secrets.token_hex(24)
    suite = Worker("test_lists")
    suite.setUp()
    db = tmp / ".t3/userdata/statev2.sqlite"
    db.parent.mkdir(parents=True)
    import sqlite3

    with sqlite3.connect(db) as target:
        suite.db.backup(target)
    suite.doCleanups()
    cli = tmp / "t3"
    cli.write_text("""#!/usr/bin/env python3
import sys,json,os
with open(os.path.expanduser('~/sent'),'a') as f:
    print(json.dumps([sys.argv[1:],sys.stdin.read()]),file=f)
print('{"threadId":"2"}')
""")
    cli.chmod(0o700)
    async with await asyncssh.listen(
        "127.0.0.1",
        0,
        server_factory=server.Server,
        server_host_keys=[key],
        process_factory=server.session,
        encoding=None,
        allow_pty=False,
    ) as listener:
        with socket.socket() as bridge:
            bridge.bind(("127.0.0.1", 0))
            bridge.listen()
            port = bridge.getsockname()[1]

            def serve():
                while True:
                    try:
                        conn, _ = bridge.accept()
                    except OSError:
                        return
                    threading.Thread(
                        target=wsbridge.serve,
                        args=(
                            conn,
                            {"test": ("127.0.0.1", listener.get_port())},
                            secret.encode(),
                        ),
                        daemon=True,
                    ).start()

            threading.Thread(target=serve, daemon=True).start()
            args = [
                "127.0.0.1",
                str(port if through_bridge else listener.get_port()),
                key.get_fingerprint(),
                code,
            ]
            if through_bridge:
                args.append(secret)
            print("Emulating", "bridge" if through_bridge else "Wi-Fi", flush=True)
            cmd = await asyncio.create_subprocess_exec(
                "java", "-Duser.home=" + str(tmp), "-cp", sys.argv[1], "Emulator", *args
            )
            assert await asyncio.wait_for(cmd.wait(), 70) == 0
            messages = [json.loads(x) for x in (tmp / "sent").read_text().splitlines()]
            assert len(messages) == 2 and [m[0][1] for m in messages] == [
                "send",
                "start",
            ]
            assert [m[1] for m in messages] == [
                "Reply from the emulator",
                "New project thread",
            ]
            print("Verified single delivery of reply and start to isolated test CLI.")


for through_bridge in (False, True):
    with tempfile.TemporaryDirectory() as directory:
        asyncio.run(main(Path(directory), through_bridge))
