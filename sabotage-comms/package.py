#!/usr/bin/env python3
"""Pack the player handout for sabotage-comms.

Zips everything under challenge/ (which carries a *local testing* flag -zeroday{local_flag_for_testing}

    python3 package.py
"""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo
import hashlib
import io

ROOT = Path(__file__).resolve().parent
NAME = ROOT.name                      # sabotage-comms
SRC = ROOT / "challenge"              # everything handed to players
RELEASE = ROOT / "release"
EPOCH = (2026, 1, 1, 0, 0, 0)         # fixed mtime -> reproducible archive


def build_zip_bytes() -> bytes:
    buf = io.BytesIO()
    with ZipFile(buf, "w", ZIP_DEFLATED) as z:
        for path in sorted(p for p in SRC.rglob("*") if p.is_file()):
            arcname = f"{NAME}/{path.relative_to(SRC).as_posix()}"
            info = ZipInfo(arcname, date_time=EPOCH)
            info.compress_type = ZIP_DEFLATED
            mode = 0o755 if path.suffix in ("", ".sh") else 0o644
            info.external_attr = (mode & 0xFFFF) << 16
            z.writestr(info, path.read_bytes())
    return buf.getvalue()


def main() -> None:
    if not SRC.is_dir():
        raise SystemExit(f"missing handout folder: {SRC}")
    RELEASE.mkdir(exist_ok=True)
    for old in RELEASE.glob(f"{NAME}-*.zip"):   # keep only the current build
        old.unlink()
    data = build_zip_bytes()
    digest = hashlib.sha256(data).hexdigest()
    out = RELEASE / f"{NAME}-{digest}.zip"
    out.write_bytes(data)
    print(f"{out.relative_to(ROOT).as_posix()}  ({len(data):,} bytes)")
    print(f"sha256: {digest}")


if __name__ == "__main__":
    main()
