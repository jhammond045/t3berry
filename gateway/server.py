"""T3Berry v1. Single SSH exec only. No forwarding, shell, file access or PTY."""

import asyncio
import json
import shlex
import struct
import sys
import time
from pathlib import Path

import asyncssh

from . import access

WORKER = Path(__file__).with_name("worker.py")
HOSTS = ["local"]
VOICE = False
PEER = None
voice_lock = asyncio.Lock()
model = None


class Server(asyncssh.SSHServer):
    device = None
    ticket = None

    def connection_made(self, conn):
        if PEER and conn.get_extra_info("peername")[0] != PEER:
            conn.close()

    def password_auth_supported(self):
        return True

    def validate_password(self, username, password):
        if username == "pair":
            self.ticket = access.enroll(password)
            if self.ticket:
                self.device = self.ticket[0]
                return True
            return False
        if access.verify(username, password):
            self.device = username
            return True
        return False


async def ask(host, op, ident="", page=0, text=""):
    if host not in HOSTS or op not in (
        "projects",
        "active",
        "finished",
        "all",
        "waiting",
        "busy",
        "settled",
        "read",
        "start",
        "send",
    ):
        raise ValueError("Unknown machine or action")
    if not 0 <= page <= 10000 or len(ident) > 180 or len(text) > 8192:
        raise ValueError("Invalid request")
    # Only the constant worker source goes in argv. All phone input travels via stdin.
    argv = (
        [sys.executable, str(WORKER)]
        if host == "local"
        else [
            "ssh",
            "-T",
            "-oBatchMode=yes",
            "-oConnectTimeout=6",
            host,
            'export PATH="$HOME/.local/bin:/opt/homebrew/bin:$PATH"; python3 -c '
            + shlex.quote(WORKER.read_text()),
        ]
    )
    proc = await asyncio.create_subprocess_exec(*argv, stdin=-1, stdout=-1, stderr=-1)
    try:
        output, _ = await asyncio.wait_for(
            proc.communicate(json.dumps([op, ident, page, text]).encode()), 45
        )
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
    if proc.returncode:
        raise ValueError(host + " unavailable. Check delivery before resending.")
    data = json.loads(output)
    if isinstance(data, dict):
        raise ValueError(data["error"])
    return data


def transcribe(audio, rate):
    global model
    import io

    import av
    import numpy as np
    from faster_whisper import WhisperModel

    if model is None:
        model = WhisperModel(
            "base.en",
            device="cpu",
            compute_type="int8",
            cpu_threads=3,
            local_files_only=True,
        )
    # Only in-memory audio. Never resolve network or external media references.
    fmt = {b"RIFF": "wav", b"#!AM": "amr", b"OggS": "ogg", b"fLaC": "flac"}.get(
        audio[:4]
    )
    if audio[4:8] == b"ftyp":
        fmt = "mov"
    if not fmt:
        fmt = "s16le"
    options = (
        {"sample_rate": str(rate or 8000), "ch_layout": "mono"}
        if fmt == "s16le"
        else {}
    )
    options["protocol_whitelist"] = "pipe"
    resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
    frames = []
    with av.open(io.BytesIO(audio), format=fmt, options=options) as source:
        samples = 0
        for frame in source.decode(audio=0):
            for out in resampler.resample(frame):
                samples += out.samples
                if samples > 16000 * 65:
                    raise ValueError("Record up to one minute")
                frames.append(out.to_ndarray().flatten())
    if not frames:
        raise ValueError("No recording")
    samples = np.concatenate(frames).astype(np.float32) / 32768
    segments, _ = model.transcribe(samples, language="en", beam_size=2, vad_filter=True)
    words = " ".join(s.text.strip() for s in segments).strip()
    if not words:
        raise ValueError("No speech detected. Try again.")
    return words


async def dispatch(packet):
    header, _, body = packet.partition(b"\n")
    if len(header) > 256:
        raise ValueError("Bad header")
    op, host, ident, page = header.decode().split("\t")
    if op == "machines":
        return [
            [h, h, "Projects and threads" + (" + voice" if VOICE else "")]
            for h in HOSTS
        ]
    if op == "voice":
        if not VOICE:
            raise ValueError("Voice is off. Run t3berry setup --voice on the computer.")
        rate = int(page)
        if rate and not 4000 <= rate <= 96000:
            raise ValueError("Bad recording rate")
        async with voice_lock:
            return [await asyncio.to_thread(transcribe, body, rate)]
    return await ask(host, op, ident, int(page), body.decode())


async def session(proc):
    try:
        if proc.command != "t3berry-v1" or proc.term_type:
            return
        owner = proc.get_extra_info("connection").get_owner()
        until = time.monotonic() + 3600
        while time.monotonic() < until:
            size = struct.unpack(
                ">I", await asyncio.wait_for(proc.stdin.readexactly(4), 600)
            )[0]
            if size > 3200000 or size < 4:
                return
            packet = await asyncio.wait_for(proc.stdin.readexactly(size), 90)
            if not access.active(owner.device) or time.monotonic() >= until:
                return
            try:
                if owner.ticket is not None:
                    if packet != b"pair\t\t\t0\n":
                        return
                    rows = list(owner.ticket)
                    owner.ticket = None
                else:
                    rows = await dispatch(packet)
                fields = ["ok"]
                for row in rows:
                    fields.extend(row if isinstance(row, list) else [row])
                answer = "\0".join(str(f).replace("\0", " ") for f in fields).encode()
                if len(answer) > 256000:
                    raise ValueError("Response too large")
            except Exception as exc:
                print("Request failed:", type(exc).__name__, flush=True)
                answer = (
                    b"error\0"
                    + (
                        str(exc)[:180]
                        if type(exc) == ValueError
                        else "Check connection and delivery before retrying."
                    ).encode()
                )
            proc.stdout.write(struct.pack(">I", len(answer)) + answer)
            await proc.stdout.drain()
    except (asyncio.IncompleteReadError, TimeoutError, asyncssh.Error, ConnectionError):
        pass
    finally:
        proc.exit(0)


async def serve(config, ready=None):
    global HOSTS, PEER, VOICE
    HOSTS = ["local", *config["machines"]]
    PEER = config.get("peer")
    VOICE = config["voice"]
    async with await asyncssh.listen(
        config["bind"],
        config["port"],
        server_factory=Server,
        server_host_keys=[str(access.HOME / "host")],
        process_factory=session,
        encoding=None,
        allow_pty=False,
        login_timeout=30,
        window=8388608,
    ) as listener:
        if ready:
            ready(listener)
        await asyncio.Future()
