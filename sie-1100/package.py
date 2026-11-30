#!/usr/bin/env python3
"""Pack the player handout for sie-1100.

The handout is the appliance disk image *as built*. That image carries only
the local testing flag (``zeroday{local_flag_for_testing}``) as both the
management and root placeholder: the real flags are written at boot on the
live instance from a separate read-only drive and never touch this image (see
src/firmware/run.sh and src/runtime/entrypoint.sh). So the disk image is safe
to hand out, and this script refuses to package it if that ever stops being
true.

This script pulls that image straight out of the challenge container image,
writes ``challenge/SHA256SUMS``, refuses to continue if a real flag ever shows
up in the bytes, and zips ``challenge/`` reproducibly (fixed timestamps, sorted
order, real deflate compression) into ``release/sie-1100.zip`` -- Honeywell's
``make dist`` layout (``sie-1100/README.md``, ``SHA256SUMS``,
``appliance/appliance.img``). kona.yaml attaches that zip as-is
(``attachments.preCompressed``): kona's own packing stores files uncompressed,
which would make the download ~640 MiB instead of ~100 MiB. The archive's
sha256 is printed and written next to it.

    python3 package.py                      # build/extract from ckctf-sie-1100:latest
    IMAGE=ckctf-sie-1100:test python3 package.py
    SKIP_EXTRACT=1 python3 package.py       # reuse challenge/appliance/appliance.img

The appliance image is large (~640 MiB) and generated, so it is git-ignored;
run this script to (re)produce it. Needs a working ``docker`` on PATH.
"""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo
import hashlib
import io
import os
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
NAME = ROOT.name                      # sie-1100
SRC_CTX = ROOT / "src"                # container build context
HANDOUT = ROOT / "challenge"          # everything handed to players
IMG = HANDOUT / "appliance" / "appliance.img"
SUMS = HANDOUT / "SHA256SUMS"
RELEASE = ROOT / "release"
EPOCH = (2026, 1, 1, 0, 0, 0)         # fixed mtime -> reproducible archive

IMAGE = os.environ.get("IMAGE", "ckctf-sie-1100:latest")
CHUNK = 4 << 20


def run(*cmd: str) -> None:
    subprocess.run(cmd, check=True)


def ensure_container_image() -> None:
    have = subprocess.run(["docker", "image", "inspect", IMAGE],
                          stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL).returncode == 0
    if have:
        return
    print(f"building {IMAGE} from {SRC_CTX} (this takes a while)")
    run("docker", "build", "-t", IMAGE, str(SRC_CTX))


def extract_image() -> None:
    """Copy /app/appliance.img out of a *created* (never started) container.

    The image is taken before boot, so it is the pristine, placeholder-flag
    build; a running container would have had the real flag copied onto its
    root filesystem.
    """
    ensure_container_image()
    IMG.parent.mkdir(parents=True, exist_ok=True)
    cid = subprocess.check_output(["docker", "create", IMAGE]).decode().strip()
    try:
        run("docker", "cp", f"{cid}:/app/appliance.img", str(IMG))
    finally:
        subprocess.run(["docker", "rm", cid], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)


PLACEHOLDER = b"zeroday{local_flag_for_testing}"
FLAG_RE = re.compile(rb"zeroday\{[^}\n]{0,200}\}")


def real_flags() -> list[bytes]:
    """The live flags (scored root flag + management milestone)."""
    flags = []
    for name in ("flag.txt",):
        path = SRC_CTX / name
        if path.is_file():
            flags.append(path.read_bytes().strip())
    if not flags:
        raise SystemExit(f"no real flags found under {SRC_CTX}")
    return flags


def assert_no_real_flag() -> None:
    """Stream the image; refuse to package it unless the only flag-shaped
    strings in it are the local testing placeholder."""
    real = real_flags()
    overlap = 256                    # longer than any flag match
    tail = b""
    found: set[bytes] = set()
    with IMG.open("rb") as fh:
        while True:
            chunk = fh.read(CHUNK)
            if not chunk:
                break
            window = tail + chunk
            for flag in real:
                if flag in window:
                    raise SystemExit(
                        "REFUSING TO PACKAGE: a real flag is present in "
                        f"{IMG}. Extract from the image, not a booted container.")
            found.update(FLAG_RE.findall(window))
            tail = window[-overlap:]
    unexpected = sorted(found - {PLACEHOLDER})
    if unexpected:
        raise SystemExit(
            f"REFUSING TO PACKAGE: unexpected flag-like strings in {IMG}: "
            + ", ".join(s.decode(errors="replace") for s in unexpected))
    if PLACEHOLDER not in found:
        raise SystemExit(
            f"sanity check failed: {PLACEHOLDER.decode()} not found in {IMG}; "
            "is this the right image?")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(CHUNK), b""):
            h.update(chunk)
    return h.hexdigest()


def handout_files():
    """The files that actually go to players: not SHA256SUMS, not .gitkeep."""
    for path in sorted(p for p in HANDOUT.rglob("*") if p.is_file()):
        if path == SUMS or path.name == ".gitkeep":
            continue
        yield path


def write_sums() -> None:
    # Hash every handout file except SHA256SUMS itself, relative to challenge/.
    entries = []
    for path in handout_files():
        rel = path.relative_to(HANDOUT).as_posix()
        entries.append(f"{sha256_file(path)}  {rel}")
    SUMS.write_text("\n".join(entries) + "\n")


def build_zip_bytes() -> bytes:
    # Everything players get: the handout files plus the SHA256SUMS written
    # just before this runs; never the internal .gitkeep.
    members = sorted(set(handout_files()) | {SUMS})
    buf = io.BytesIO()
    with ZipFile(buf, "w", ZIP_DEFLATED) as z:
        for path in members:
            arcname = f"{NAME}/{path.relative_to(HANDOUT).as_posix()}"
            info = ZipInfo(arcname, date_time=EPOCH)
            info.compress_type = ZIP_DEFLATED
            mode = 0o755 if path.suffix == ".sh" else 0o644
            info.external_attr = (mode & 0xFFFF) << 16
            z.writestr(info, path.read_bytes())
    return buf.getvalue()


def main() -> None:
    if not HANDOUT.is_dir():
        raise SystemExit(f"missing handout folder: {HANDOUT}")
    if os.environ.get("SKIP_EXTRACT") != "1":
        extract_image()
    if not IMG.is_file():
        raise SystemExit(
            f"missing {IMG}; run without SKIP_EXTRACT to generate it")
    assert_no_real_flag()
    write_sums()
    RELEASE.mkdir(exist_ok=True)
    for old in RELEASE.glob(f"{NAME}*.zip*"):   # keep only the current build
        old.unlink()
    data = build_zip_bytes()
    digest = hashlib.sha256(data).hexdigest()
    out = RELEASE / f"{NAME}.zip"          # stable name: kona.yaml points here
    out.write_bytes(data)
    out.with_name(out.name + ".sha256").write_text(f"{digest}  {out.name}\n")
    print(f"{out.relative_to(ROOT).as_posix()}  ({len(data):,} bytes)")
    print(f"sha256: {digest}")


if __name__ == "__main__":
    sys.exit(main())
