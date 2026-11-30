#!/usr/bin/env python3
"""Sign a bare-metal flight payload into a K3FL slot image (organizer key)."""

from __future__ import annotations

import argparse
import struct
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization

K3FL = 0x4C46334B
FLIGHT_HEADER_SIZE = 80
FLIGHT_BASE = 0x000B0000
FLIGHT_SIZE = 0x00080000
DEFAULT_ENTRY = FLIGHT_BASE + FLIGHT_HEADER_SIZE  # 0x000B0050


def load_private_key(path: Path) -> Ed25519PrivateKey:
    data = path.read_bytes()
    if path.suffix == ".pem" or data.startswith(b"-----"):
        return serialization.load_pem_private_key(data, password=None)
    raise SystemExit(f"unsupported private key format (expected PEM): {path}")


def build_k3fl(payload: bytes, entry: int, signature: bytes) -> bytes:
    if len(signature) != 64:
        raise SystemExit("signature must be 64 bytes")
    if len(payload) > (FLIGHT_SIZE - FLIGHT_HEADER_SIZE):
        raise SystemExit("payload exceeds flight slot")
    hdr = struct.pack(
        "<IIII",
        K3FL,
        FLIGHT_HEADER_SIZE,
        len(payload),
        entry,
    ) + signature
    assert len(hdr) == FLIGHT_HEADER_SIZE
    blob = hdr + payload
    return blob + bytes(FLIGHT_SIZE - len(blob))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--payload", type=Path, required=True, help="raw flight payload (.bin)")
    parser.add_argument("--sk", type=Path, required=True, help="organizer Ed25519 PEM private key")
    parser.add_argument("--entry", type=lambda s: int(s, 0), default=DEFAULT_ENTRY)
    parser.add_argument("--out", type=Path, required=True, help="padded K3FL flight image")
    parser.add_argument(
        "--out-unpadded",
        type=Path,
        help="optional header+payload without FLIGHT_SIZE padding",
    )
    args = parser.parse_args()

    payload = args.payload.read_bytes()
    if not payload:
        raise SystemExit("empty payload")
    if args.entry < FLIGHT_BASE or args.entry >= (FLIGHT_BASE + FLIGHT_SIZE):
        raise SystemExit(f"entry {args.entry:#x} outside flight slot")

    private = load_private_key(args.sk)
    signature = private.sign(payload)
    image = build_k3fl(payload, args.entry, signature)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(image)
    if args.out_unpadded is not None:
        args.out_unpadded.write_bytes(image[: FLIGHT_HEADER_SIZE + len(payload)])

    print(f"signed flight {args.out} (payload {len(payload)} entry {args.entry:#x})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
