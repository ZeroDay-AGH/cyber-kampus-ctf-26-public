#!/usr/bin/env python3
"""Organizer solver for Lost Telecommand (argparse + pwntools)."""

from __future__ import annotations

import argparse
import re
import sys

from pwn import context, log, p8, p16, p32, remote, success

context.log_level = "info"

STATUS_FRAME = bytes.fromhex("D3 91 10 03 57 00 00 01 10 5B B3")


def crc16(data: bytes) -> int:
    crc = 0xFFFF
    for octet in data:
        crc ^= octet << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def rotate_left_32(value: int, count: int) -> int:
    value &= 0xFFFFFFFF
    return ((value << count) | (value >> (32 - count))) & 0xFFFFFFFF


def derive_session_fields(
    seed: int, sequence: int | None = None
) -> tuple[int, int]:
    """Match firmware ``ltcp_derive_session`` (response depends on frame sequence)."""

    mixed = rotate_left_32((seed & 0xFFFFFFFF) ^ 0xA5C31F27, 7)
    high = (mixed >> 16) & 0xFFFF
    low = mixed & 0xFFFF
    if sequence is None:
        sequence = (high + low + 0xBEEF) & 0xFFFF
    derived = (high + low + (0xBEEF ^ sequence)) & 0xFFFF
    base = (mixed + 0x3D6E20C5) & 0xFFFFFFFF
    repeated = ((derived << 16) | derived) & 0xFFFFFFFF
    response = (base ^ repeated) & 0xFFFFFFFF
    return sequence, response


def build_diagnostic_frame(seed: int, sequence: int | None = None) -> bytes:
    sequence, response = derive_session_fields(seed, sequence)
    body = p8(0xD7) + p8(0x07) + p32(response)
    frame = b"\xD3\x91\x10\x03\x57" + p16(sequence) + p8(len(body)) + body
    return frame + p16(crc16(frame[2:]), endianness="big")


def spaced_hex(payload: bytes) -> str:
    return " ".join(f"{octet:02X}" for octet in payload)


def extract_seed(banner_line: str) -> int:
    match = re.search(r"SEED=([0-9A-Fa-f]{8})", banner_line)
    if match is None:
        raise RuntimeError(f"banner missing SEED: {banner_line!r}")
    return int(match.group(1), 16)


def recv_line(io) -> str:
    line = io.recvline(timeout=10)
    if not line:
        raise RuntimeError("UART EOF (verifier session failed to start?)")
    return line.decode("ascii", errors="replace").rstrip("\r\n")


def expect_in(haystack: str, needle: str) -> None:
    if needle not in haystack:
        raise RuntimeError(f"missing {needle!r} in {haystack!r}")


def solve_uart(
    host: str,
    port: int,
    *,
    seed: int | None = None,
    sequence: int | None = None,
) -> str:
    r = remote(host, port)
    try:
        banner = recv_line(r)
        ready = recv_line(r)
        expect_in(ready, "LTCP/1 READY")
        if seed is None:
            seed = extract_seed(banner)
        else:
            log.info("using overridden seed %#08x", seed)

        frame = build_diagnostic_frame(seed, sequence)
        log.info("seed=%08X diagnostic=%s", seed, spaced_hex(frame))
        r.send(frame)

        diag = recv_line(r)
        expect_in(diag, "DIAGNOSTIC")
        proof = recv_line(r)
        expect_in(proof, "LOCAL_PROOF_OK")

        r.send(STATUS_FRAME)
        status = recv_line(r)
        expect_in(status, "MODE=DIAGNOSTIC")

        flag_line = recv_line(r)
        if not flag_line.startswith("FLAG "):
            raise RuntimeError(f"expected FLAG line, got {flag_line!r}")
        return flag_line[len("FLAG ") :]
    finally:
        r.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lost Telecommand organizer solver")
    parser.add_argument("--host", default="127.0.0.1", help="UART proxy host")
    parser.add_argument("--port", type=int, default=43210, help="UART proxy port")
    parser.add_argument(
        "--seed",
        type=lambda text: int(text, 0),
        help="override mission seed (default: parse boot banner)",
    )
    parser.add_argument(
        "--sequence",
        type=lambda text: int(text, 0),
        help="override frame sequence (default: canonical derived value)",
    )
    args = parser.parse_args(argv)

    flag = solve_uart(
        args.host,
        args.port,
        seed=args.seed,
        sequence=args.sequence,
    )
    success("flag = %s", flag)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as err:
        print(f"solve: {err}", file=sys.stderr)
        raise SystemExit(1) from err
