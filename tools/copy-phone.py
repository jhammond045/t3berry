"""Copy a public build to a mounted BlackBerry USB volume."""

import json
import os
import subprocess
from pathlib import Path

root = Path(__file__).resolve().parents[1]
files = [root / "out" / ("t3berry." + ext) for ext in ("jar", "jad")]
listing = json.loads(
    subprocess.check_output(
        ["lsblk", "-Jbo", "PATH,TRAN,VENDOR,MODEL,SIZE,FSTYPE,MOUNTPOINT,RO"]
    )
)
phones = [
    d
    for d in listing["blockdevices"]
    if d["tran"] == "usb"
    and (d["vendor"] or "").strip() == "RIM"
    and (d["model"] or "").strip() in ("BlackBerry", "BlackBerry SD")
]
for d in sorted(phones, key=lambda dev: dev["model"]):
    for vol in d.get("children", [d]):
        if not vol["size"] or vol["ro"] or vol["fstype"] not in ("vfat", "exfat"):
            continue
        mounted = vol["mountpoint"]
        if not mounted:
            subprocess.run(
                ["udisksctl", "mount", "--no-user-interaction", "-b", vol["path"]],
                check=True,
            )
            mounted = subprocess.check_output(
                ["findmnt", "-no", "TARGET", "-S", vol["path"]], text=True
            ).strip()
        if not mounted or not os.path.ismount(mounted):
            raise SystemExit("Mount not accessible")
        try:
            dest = Path(mounted) / "BlackBerry" / "documents" / "T3Berry"
            if not dest.resolve().is_relative_to(Path(mounted).resolve()):
                raise SystemExit("Invalid phone directory")
            dest.mkdir(parents=True, exist_ok=True)
            for src in files:
                target = dest / src.name
                if not target.exists():
                    with target.open("xb") as f:
                        f.write(src.read_bytes())
                        f.flush()
                        os.fsync(f.fileno())
                if target.read_bytes() != src.read_bytes():
                    raise SystemExit("Different file already present. No overwrite.")
            print("Verified", dest)
        finally:
            if not vol["mountpoint"]:
                subprocess.run(
                    [
                        "udisksctl",
                        "unmount",
                        "--no-user-interaction",
                        "-b",
                        vol["path"],
                    ],
                    check=True,
                )
        raise SystemExit(0)
raise SystemExit("No writable BlackBerry USB storage")
