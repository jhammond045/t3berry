"""Local enrollment state. No plaintext pairing codes, PINs or device tokens on disk."""

import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path

HOME = Path(os.environ.get("T3BERRY_HOME", Path.home() / ".config/t3berry-gateway"))
PIN = re.compile("[0-9]{6,12}")


def digest(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1)


@contextmanager
def state():
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(HOME / "devices.db")) as db, db:
        db.execute(
            "create table if not exists devices(id text primary key, salt blob, digest blob, created integer)"
        )
        db.execute(
            "create table if not exists tickets(salt blob, digest blob, expires integer, failures integer)"
        )
        db.execute("create table if not exists failures(id text, at integer)")
        yield db


def issue():
    code = f"{secrets.randbelow(10**9):09d}"
    salt = secrets.token_bytes(16)
    with state() as db:
        db.execute("delete from tickets")
        db.execute(
            "insert into tickets values(?,?,?,0)",
            (salt, digest(code, salt), int(time.time()) + 300),
        )
    return code


def enroll(password):
    code, _, pin = password.partition(":")
    if not PIN.fullmatch(pin) or not re.fullmatch("[0-9]{9}", code):
        return None
    with state() as db:
        db.execute("begin immediate")
        ticket = db.execute(
            "select salt,digest from tickets where expires>? and failures<5",
            (int(time.time()),),
        ).fetchone()
        if not ticket:
            return None
        if not hmac.compare_digest(digest(code, ticket[0]), ticket[1]):
            db.execute("update tickets set failures=failures+1")
            return None
        db.execute("delete from tickets")
        device = secrets.token_hex(8)
        token = secrets.token_hex(32)
        salt = secrets.token_bytes(16)
        db.execute(
            "insert into devices values(?,?,?,?)",
            (device, salt, digest(token + ":" + pin, salt), int(time.time())),
        )
        return device, token


def verify(device, password):
    if not re.fullmatch("[0-9a-f]{16}", device) or not re.fullmatch(
        "[0-9a-f]{64}:[0-9]{6,12}", password
    ):
        return False
    now = int(time.time())
    with state() as db:
        db.execute("delete from failures where at<=?", (now - 300,))
        row = db.execute(
            "select salt,digest from devices where id=?", (device,)
        ).fetchone()
        if (
            not row
            or db.execute(
                "select count(*) from failures where id=?", (device,)
            ).fetchone()[0]
            >= 5
        ):
            return False
        if not hmac.compare_digest(digest(password, row[0]), row[1]):
            db.execute("insert into failures values(?,?)", (device, now))
            return False
        db.execute("delete from failures where id=?", (device,))
        return True


def active(device):
    with state() as db:
        return bool(
            db.execute("select 1 from devices where id=?", (device,)).fetchone()
        )


def revoke(device):
    with state() as db:
        db.execute("delete from tickets")
        return db.execute("delete from devices where id=?", (device,)).rowcount
