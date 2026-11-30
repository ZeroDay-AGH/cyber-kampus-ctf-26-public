#!/usr/bin/env python3
"""Build the isolated QSPI flight-data recorder image (recorder.img).

Used at container start by runtime/entrypoint.sh from CTF_FLAG, and by CMake
for local organizer smokes.
"""

from __future__ import annotations

import argparse
import os
import struct
import zlib
from pathlib import Path

# Keep in sync with organizer/qspi_map.h (not shipped in Mask-ROM / BL / diag).
K3RC = 0x4352334B
VERSION = 0x00010000
HEADER_SIZE = 32
IMAGE_SIZE = 0x00100000  # 1 MiB — QEMU m25p80
CAPSULE_MAX = 0x00010000

DEFAULT_FLAG = "flag{kestrel3-qspi-recorder-capsule}"


def build_capsule(payload: bytes) -> bytes:
    if len(payload) > (CAPSULE_MAX - HEADER_SIZE):
        raise SystemExit("capsule payload exceeds reserved region")
    crc = zlib.crc32(payload) & 0xFFFFFFFF
    hdr = struct.pack(
        "<IIIIIIII",
        K3RC,
        VERSION,
        HEADER_SIZE,
        len(payload),
        crc,
        0,
        0,
        0,
    )
    assert len(hdr) == HEADER_SIZE
    return hdr + payload


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--flag",
        default=os.environ.get("CTF_FLAG", DEFAULT_FLAG),
        help="Incident capsule flag text (or set CTF_FLAG)",
    )
    parser.add_argument(
        "--payload-file",
        type=Path,
        help="Optional raw capsule body (overrides --flag)",
    )
    args = parser.parse_args()

    if args.payload_file is not None:
        body = args.payload_file.read_bytes()
    else:
        body = (
            "KESTREL-3 FLIGHT DATA RECORDER\n"
            "INCIDENT CAPSULE / ARCHIVE\n"
            f"FLAG={args.flag}\n"
        ).encode("utf-8")

    capsule = build_capsule(body)
    image = bytearray([0xFF] * IMAGE_SIZE)
    image[0 : len(capsule)] = capsule

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(image)
    print(f"QSPI recorder {args.out} ({len(image)} bytes, capsule {len(capsule)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
