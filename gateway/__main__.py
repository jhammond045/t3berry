"""T3Berry self-hosted gateway command line."""

import argparse
import asyncio
import datetime
import ipaddress
import json
import os
import platform
import plistlib
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
from pathlib import Path

import asyncssh

from . import access, server, worker

HOME = access.HOME
CONFIG = HOME / "config.json"
HOST_KEY = HOME / "host"
SERVICE = "org.t3berry.gateway"
ROOT = Path(__file__).resolve().parents[1]


def local_address():
    # A connected datagram socket selects the outbound interface without sending a packet.
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def address(value):
    ip = ipaddress.IPv4Address(value)
    if not any(
        ip in ipaddress.ip_network(n)
        for n in (
            "10.0.0.0/8",
            "172.16.0.0/12",
            "192.168.0.0/16",
            "100.64.0.0/10",
            "127.0.0.0/8",
        )
    ):
        raise ValueError("Choose a private IPv4 address with --bind.")
    return str(ip)


def validate(c):
    address(c["bind"])
    if c.get("peer"):
        address(c["peer"])
    if not 1024 <= c["port"] <= 65535:
        raise ValueError("Choose a port from 1024 to 65535")
    for name in c["machines"]:
        if name in ("local", "page") or not re.fullmatch(
            "[a-zA-Z0-9][a-zA-Z0-9_.-]{0,62}", name
        ):
            raise ValueError("Use simple SSH aliases. 'local' and 'page' are reserved.")
    return c


def config():
    if not CONFIG.exists():
        raise ValueError("Run t3berry setup first.")
    return validate(json.loads(CONFIG.read_text()))


def check_t3():
    t3 = shutil.which("t3") or str(Path.home() / ".local/bin/t3")
    if not Path(t3).is_file() or not worker.DB.is_file():
        raise ValueError("Install T3 Code, start its server and open a project first.")
    with sqlite3.connect(worker.DB.as_uri() + "?mode=ro", uri=True) as db:
        projects = worker.request(db, "projects")
        db.rollback()
        worker.request(db, "active")
    if not projects:
        raise ValueError("Add a project in T3 Code first.")
    result = subprocess.run(
        [t3, "thread", "list", "--project", projects[0][0], "--json"],
        capture_output=True,
        timeout=25,
    )
    if result.returncode or not isinstance(json.loads(result.stdout), list):
        raise ValueError("Cannot reach T3 Code. Check t3 status and the thread CLI.")
    print(f"T3 Code ready. Found {len(projects)} projects.")


def pair(c):
    key = asyncssh.read_private_key(HOST_KEY)
    print(f"Gateway {c['bind']}   Port {c['port']}")
    print("Check that this fingerprint matches the phone before entering the code.")
    print(key.get_fingerprint())
    print("One-use code (5 minutes):", access.issue(), flush=True)


def setup(args):
    c = (
        config()
        if CONFIG.exists()
        else dict(bind=local_address(), port=8799, machines=[], voice=False)
    )
    for k in ("bind", "port", "machines", "peer", "voice"):
        if getattr(args, k) is not None:
            c[k] = getattr(args, k)
    if not args.bind and sys.stdin.isatty():
        print("Use a trusted Wi-Fi network. Paired phones can run your T3 agents.")
        c["bind"] = input(f"Computer LAN address [{c['bind']}] ").strip() or c["bind"]
    validate(c)
    if c["bind"].startswith("127."):
        print("Loopback mode. Only a bridge on this computer can connect.")
    check_t3()
    if c["voice"]:
        from faster_whisper import WhisperModel

        print("Preparing the local English speech model...")
        WhisperModel("base.en", device="cpu", compute_type="int8", cpu_threads=3)
    if not HOST_KEY.exists():
        with HOST_KEY.open("xb") as f:
            f.write(asyncssh.generate_private_key("ssh-ed25519").export_private_key())
    tmp = CONFIG.with_suffix(".tmp")
    tmp.write_text(json.dumps(c, indent=2) + "\n")
    tmp.replace(CONFIG)
    return c


def service(remove):
    # Use a stable extracted directory. No sudo and no shell interpolation of user data.
    if not remove:
        config()
    env = {"PATH": os.environ["PATH"], "T3BERRY_HOME": str(HOME)}
    if any(c in str(ROOT) for c in "\n\r"):
        raise ValueError("Unsupported installation path.")
    argv = [sys.executable, "-m", "gateway", "serve"]
    if platform.system() == "Darwin":
        target = Path.home() / "Library/LaunchAgents" / (SERVICE + ".plist")
        domain = f"gui/{os.getuid()}"
        if target.exists():
            subprocess.run(["launchctl", "bootout", domain, str(target)], check=False)
        if remove:
            target.unlink(missing_ok=True)
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(
            plistlib.dumps(
                dict(
                    Label=SERVICE,
                    ProgramArguments=argv,
                    EnvironmentVariables=env,
                    WorkingDirectory=str(ROOT),
                    RunAtLoad=True,
                    KeepAlive=True,
                    StandardErrorPath=str(HOME / "errors.log"),
                )
            )
        )
        subprocess.run(["launchctl", "bootstrap", domain, str(target)], check=True)
    elif platform.system() == "Linux":
        target = Path.home() / ".config/systemd/user" / (SERVICE + ".service")
        cmd = ["systemctl", "--user"]
        if remove:
            if not target.exists():
                return
            subprocess.run(cmd + ["disable", target.name], check=True)
            if (
                subprocess.run(cmd + ["is-active", "--quiet", target.name]).returncode
                == 0
            ):
                subprocess.run(cmd + ["stop", target.name], check=True)
            target.unlink(missing_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)

            def quoted(s):
                return json.dumps(s, ensure_ascii=False).replace("%", "%%")

            unit = (
                "[Unit]\nDescription=T3Berry gateway\n[Service]\nWorkingDirectory="
                + str(ROOT).replace("%", "%%")
                + "\n"
            )
            unit += "ExecStart=" + " ".join(map(quoted, argv)) + "\n"
            unit += "".join(
                "Environment=" + quoted(k + "=" + v) + "\n" for k, v in env.items()
            )
            target.write_text(
                unit
                + "Restart=on-failure\nRestartSec=10\n[Install]\nWantedBy=default.target\n"
            )
        subprocess.run(cmd + ["daemon-reload"], check=True)
        if not remove:
            subprocess.run(cmd + ["enable", target.name], check=True)
            subprocess.run(cmd + ["restart", target.name], check=True)
    else:
        raise ValueError("Use foreground mode on this platform.")


def main():
    os.umask(0o077)
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    parser = argparse.ArgumentParser(prog="t3berry")
    sub = parser.add_subparsers(dest="cmd", required=True)
    wizard = sub.add_parser(
        "setup",
        help="check T3, configure the gateway, start it and display a pairing code",
    )
    wizard.add_argument("--bind")
    wizard.add_argument(
        "--peer", help="only accept connections from this source IPv4 address"
    )
    wizard.add_argument("--port", type=int)
    wizard.add_argument("--machines", nargs="*", help="optional SSH aliases")
    wizard.add_argument("--voice", action=argparse.BooleanOptionalAction, default=None)
    wizard.add_argument(
        "--background", action="store_true", help="install a per-user service"
    )
    for name in ("serve", "pair", "devices", "doctor", "stop-service"):
        sub.add_parser(name)
    sub.add_parser("revoke").add_argument("id")
    args = parser.parse_args()
    if args.cmd == "stop-service":
        service(True)
        return
    if args.cmd == "doctor":
        check_t3()
        return
    if args.cmd == "setup":
        c = setup(args)
        if args.background:
            service(False)
            import time

            for _ in range(50):
                try:
                    with socket.create_connection(
                        (c["bind"], c["port"]), timeout=0.4
                    ) as s:
                        if s.recv(4) == b"SSH-":
                            break
                except OSError:
                    pass
                time.sleep(0.15)
            else:
                if not c.get("peer"):
                    raise ValueError(
                        "Service did not start. Check the address, port and service logs."
                    )
            pair(c)
        else:
            print("Leave this window open. Ctrl-C stops the gateway.")
            asyncio.run(server.serve(c, lambda _: pair(c)))
    elif args.cmd == "serve":
        asyncio.run(server.serve(config()))
    elif args.cmd == "pair":
        pair(config())
    elif args.cmd == "devices":
        with access.state() as db:
            for device, created in db.execute(
                "select id,created from devices order by created"
            ):
                print(
                    device,
                    datetime.datetime.fromtimestamp(
                        created, datetime.timezone.utc
                    ).isoformat(),
                )
    elif not access.revoke(args.id):
        raise ValueError("Unknown device. Use t3berry devices.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except (
        OSError,
        ValueError,
        ImportError,
        sqlite3.Error,
        subprocess.SubprocessError,
    ) as exc:
        sys.exit(f"T3Berry: {exc}")
