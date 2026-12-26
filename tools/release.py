"""Build a closed set of release files. No publishing or private build inputs."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
version = json.loads(Path("package.json").read_text())["version"]
if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
    raise ValueError("Invalid release version")
name = "T3Berry-" + version
runtime = [
    "README.md",
    "NOTICE.md",
    "LICENSE",
    "t3berry",
    "pyproject.toml",
    "uv.lock",
    "gateway/__init__.py",
    "gateway/__main__.py",
    "gateway/server.py",
    "gateway/access.py",
    "gateway/worker.py",
]
source = runtime + [
    ".gitignore",
    ".github/workflows/beta.yml",
    "package.json",
    "launch.cjs",
    "build.sh",
    "RELEASE.md",
    "site/index.html",
    "site/berry.svg",
    "site/bold.svg",
    "site/demo.js",
    "site/style.css",
    "site/fonts/manrope.woff2",
    "site/fonts/manrope-LICENSE.txt",
    "site/fonts/plex-mono.woff2",
    "site/fonts/plex-LICENSE.txt",
    "lib/fetch.sh",
    "ssh/res/icon.png",
    "tools/copy-phone.py",
    "tools/wsbridge.py",
    "tools/release.py",
    "tests/check.sh",
]
for pattern in ("ssh/src/berryssh/*/*.java", "tests/*.java", "tests/*.py"):
    source.extend(sorted(str(p) for p in Path().glob(pattern)))


def check(path, data):
    if re.search(
        rb"(?im)^-----BEGIN (?:OPENSSH |RSA |EC )?PRIVATE KEY-----|^bridgekey=\S+|^hostkey=\S+|^psk=\S+|/home/[a-z0-9_-]+/|/Users/[a-z0-9_-]+/|[a-z0-9-]+\.ts\.net\b",
        data,
    ):
        raise ValueError("Possible private setting in " + str(path))


def bundle(target, entries):
    with ZipFile(target, "w", compression=ZIP_DEFLATED) as z:
        for local, member in entries:
            local = Path(local)
            if local.is_symlink() or not local.resolve().is_relative_to(ROOT):
                raise ValueError(str(local))
            check(member, local.read_bytes())
            z.write(local, member)


def build(out):
    for path in ("t3berry.jar", "t3berry.jad"):
        shutil.copyfile(Path("out") / path, out / path)
    jar = out / "t3berry.jar"
    jad = dict(
        line.split(": ", 1) for line in (out / "t3berry.jad").read_text().splitlines()
    )
    if (
        jad["MIDlet-Version"] != version
        or jad["MIDlet-Jar-URL"] != jar.name
        or int(jad["MIDlet-Jar-Size"]) != jar.stat().st_size
    ):
        raise ValueError("Descriptor mismatch")
    with ZipFile(jar) as z:
        if "berryssh/device/T3Berry.class" not in z.namelist():
            raise ValueError("Missing MIDlet")
        for item in z.infolist():
            if item.is_dir():
                continue
            if not (
                item.filename in {"META-INF/MANIFEST.MF", "icon.png"}
                or re.fullmatch(
                    r"berryssh/(crypto|protocol|device)/[A-Za-z0-9_$]+\.class",
                    item.filename,
                )
            ):
                raise ValueError("Unexpected phone resource: " + item.filename)
            check(item.filename, z.read(item))
    for src, dest in (
        ("site/index.html", "index.html"),
        ("ssh/res/icon.png", "icon.png"),
        ("LICENSE", "LICENSE"),
        ("README.md", "README.md"),
        ("NOTICE.md", "NOTICE.md"),
    ):
        shutil.copyfile(src, out / dest)
    for path in source:
        if path.startswith("site/"):
            dest = out / Path(path).relative_to("site")
            dest.parent.mkdir(exist_ok=True)
            shutil.copyfile(path, dest)
    archive = f"T3Berry-source-{version}.zip"
    bundle(out / archive, [(p, f"{name}/{p}") for p in source])
    bundle(
        out / (name + ".zip"),
        [(p, f"{name}/{p}") for p in runtime]
        + [(out / p, f"{name}/{p}") for p in ("t3berry.jad", "t3berry.jar", archive)],
    )
    subprocess.run(
        ["npm", "pack", "--ignore-scripts", "--silent", "--pack-destination", str(out)],
        check=True,
    )
    with tarfile.open(out / f"t3berry-{version}.tgz") as tar:
        members = {i.name for i in tar.getmembers()}
        if members != {
            "package/" + p for p in runtime + ["package.json", "launch.cjs"]
        }:
            raise ValueError("Unexpected npm package files: " + str(members))
        for member in tar.getmembers():
            if not member.isfile():
                raise ValueError("Non-file package member")
            check(member.name, tar.extractfile(member).read())
    for link in re.findall(r'(?:href|src)="([^"]+)"', (out / "index.html").read_text()):
        if link.startswith(("https://", "#")):
            continue
        if link != "SHA256SUMS" and not (out / link).is_file():
            raise ValueError("Missing download " + link)
    lines = []
    for file in sorted(out.rglob("*")):
        if file.is_file():
            lines.append(
                hashlib.sha256(file.read_bytes()).hexdigest()
                + "  "
                + str(file.relative_to(out))
            )
    (out / "SHA256SUMS").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=ROOT) as temp:
        release = Path(temp)
        build(release)
        dest = ROOT / "dist"
        if dest.exists():
            # Only update generated files. Refuse stray files in the upload directory.
            if dest.is_symlink() or {p.relative_to(dest) for p in dest.rglob("*")} - {
                p.relative_to(release) for p in release.rglob("*")
            }:
                raise ValueError(
                    "Unexpected files in dist. Move them before packaging."
                )
        dest.mkdir(exist_ok=True)
        for file in release.rglob("*"):
            target = dest / file.relative_to(release)
            if target.is_symlink():
                raise ValueError("Unexpected symlink in dist")
            if file.is_dir():
                target.mkdir(exist_ok=True)
                continue
            file.chmod(0o644)
            file.replace(target)
        print("Verified release bundle in dist/")
