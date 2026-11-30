#!/usr/bin/env python3
"""Assemble the NOR image: Mask-ROM + meta + banks + diagnostic + junk flight."""

from __future__ import annotations

import argparse
import struct
import zlib
from pathlib import Path

K3BL = 0x4C42334B
K3MD = 0x444D334B
K3FL = 0x4C46334B

# Keep in sync with firmware/common/include/nor_map.h
MASKROM_BASE = 0x00000000
META_BASE = 0x00004000
BANK_A_BASE = 0x00010000
BANK_SIZE = 0x00040000  # 256 KiB — large stage-1 (crypto + image parse)
BANK_B_BASE = BANK_A_BASE + BANK_SIZE  # 0x00050000
DIAG_BASE = BANK_B_BASE + BANK_SIZE  # 0x00090000
DIAG_SIZE = 0x00020000
FLIGHT_BASE = DIAG_BASE + DIAG_SIZE  # 0x000B0000
FLIGHT_SIZE = 0x00080000
NOR_IMAGE_SIZE = FLIGHT_BASE + FLIGHT_SIZE  # 0x00130000

BL_HEADER_SIZE = 32
FLIGHT_HEADER_SIZE = 80


def crc32_ieee(data: bytes) -> int:
    return zlib.crc32(data) & 0xFFFFFFFF


def bl_image(payload: bytes, generation: int, version: int = 0x00030800) -> bytes:
    length = BL_HEADER_SIZE + len(payload)
    if length > BANK_SIZE:
        raise SystemExit(f"recovery payload too large: {length:#x} > {BANK_SIZE:#x}")
    hdr = struct.pack(
        "<IIIIIIII",
        K3BL,
        length,
        0,  # entry offset within payload
        generation,
        version,
        0,  # crc placeholder
        0,
        0,
    )
    crc = crc32_ieee(hdr + payload)
    hdr = struct.pack(
        "<IIIIIIII",
        K3BL,
        length,
        0,
        generation,
        version,
        crc,
        0,
        0,
    )
    blob = hdr + payload
    return blob + bytes(BANK_SIZE - len(blob))


def meta_block(active: int, gen_a: int, gen_b: int) -> bytes:
    # reserved_crc unused; reserved0 = 1 → external recorder fitted
    block = struct.pack("<IIIIIIII", K3MD, active, gen_a, gen_b, 0, 1, 0, 0)
    return block + bytes(0x1000 - len(block))


def junk_flight(payload_size: int = 256) -> bytes:
    payload = bytes([0xA5 ^ (i & 0xFF) for i in range(payload_size)])
    signature = bytes(range(64))  # deliberately invalid under organizer key
    hdr = struct.pack(
        "<IIII",
        K3FL,
        FLIGHT_HEADER_SIZE,
        payload_size,
        0,  # entry
    ) + signature
    assert len(hdr) == FLIGHT_HEADER_SIZE
    blob = hdr + payload
    return blob + bytes(FLIGHT_SIZE - len(blob))


def load_flight(path: Path | None) -> bytes:
    if path is None:
        return junk_flight()
    blob = path.read_bytes()
    if len(blob) > FLIGHT_SIZE:
        raise SystemExit(f"flight image too large: {len(blob)} > {FLIGHT_SIZE}")
    if len(blob) < FLIGHT_HEADER_SIZE:
        raise SystemExit("flight image too small")
    return blob + bytes(FLIGHT_SIZE - len(blob))


def place(image: bytearray, base: int, blob: bytes) -> None:
    end = base + len(blob)
    if end > len(image):
        raise SystemExit("NOR placement out of range")
    image[base:end] = blob


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--maskrom", type=Path, required=True)
    parser.add_argument("--recovery", type=Path, required=True)
    parser.add_argument("--diag", type=Path, required=True)
    parser.add_argument(
        "--flight",
        type=Path,
        help="optional signed K3FL image (default: junk unsigned payload)",
    )
    parser.add_argument("--out-nor", type=Path, required=True)
    parser.add_argument("--out-bank-a", type=Path, required=True)
    parser.add_argument("--out-bank-b", type=Path, required=True)
    parser.add_argument("--generation", type=int, default=1)
    args = parser.parse_args()

    maskrom = args.maskrom.read_bytes()
    recovery = args.recovery.read_bytes()
    diag = args.diag.read_bytes()
    if len(maskrom) > 0x4000:
        raise SystemExit("mask-rom exceeds 16 KiB")
    if len(diag) > 0x20000:
        raise SystemExit("diagnostic exceeds 128 KiB")

    bank = bl_image(recovery, generation=args.generation)
    image = bytearray(bytes([0xFF]) * NOR_IMAGE_SIZE)
    place(image, MASKROM_BASE, maskrom + bytes(0x4000 - len(maskrom)))
    place(image, META_BASE, meta_block(0, args.generation, args.generation))
    place(image, BANK_A_BASE, bank)
    place(image, BANK_B_BASE, bank)
    place(image, DIAG_BASE, diag + bytes(DIAG_SIZE - len(diag)))
    place(image, FLIGHT_BASE, load_flight(args.flight))

    args.out_nor.parent.mkdir(parents=True, exist_ok=True)
    args.out_nor.write_bytes(image)
    args.out_bank_a.write_bytes(bank)
    args.out_bank_b.write_bytes(bank)
    print(f"NOR image    {args.out_nor} ({len(image)} bytes)")
    print(f"Bank A/B     {len(bank)} bytes each (payload {len(recovery)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
