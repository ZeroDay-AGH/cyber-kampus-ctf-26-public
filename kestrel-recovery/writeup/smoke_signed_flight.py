#!/usr/bin/env python3
"""QEMU smoke: boot nor_signed.bin and expect the signed flight FLAG."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD_DIR = Path(os.environ.get("BUILD_DIR", str(ROOT / "build")))
if not BUILD_DIR.is_absolute():
    BUILD_DIR = ROOT / BUILD_DIR
NOR = BUILD_DIR / "firmware" / "nor_signed.bin"
ENTRYPOINT = ROOT / "runtime" / "entrypoint.sh"
PORT = int(os.environ.get("UART_PORT", "43211"))
FLAG_TEXT = os.environ.get("CTF_FLAG", "flag{kestrel3-qspi-recorder-capsule}")
FLAG = f"FLAG={FLAG_TEXT}".encode("ascii")
SIG_OK = b"K3BOOT/1 OK STAGE=BOOTLOADER CHECK=SIGNATURE ALG=ED25519 DATA=OK"
QSPI_OK = b"K3FLIGHT/1 OK CHECK=QSPI"
CAPSULE_OK = b"K3FLIGHT/1 OK CHECK=CAPSULE"


def main() -> int:
    if not NOR.is_file():
        print("missing nor_signed.bin — run make build first", file=sys.stderr)
        return 1

    env = os.environ.copy()
    runtime = BUILD_DIR / "runtime"
    runtime.mkdir(parents=True, exist_ok=True)
    env.update(
        {
            "CTF_FLAG": FLAG_TEXT,
            "NOR_IMAGE": str(NOR),
            "RECORDER_IMAGE": str(runtime / "signed-flight-recorder.img"),
            "UART_HOST": "127.0.0.1",
            "UART_PORT": str(PORT),
        }
    )
    proc = subprocess.Popen(
        ["timeout", "20", str(ENTRYPOINT)],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        sock = None
        for _ in range(80):
            try:
                sock = socket.create_connection(("127.0.0.1", PORT), timeout=1)
                break
            except OSError:
                time.sleep(0.1)
        if sock is None:
            print("smoke-signed-flight: no UART connect", file=sys.stderr)
            return 1

        sock.settimeout(0.5)
        buf = b""
        deadline = time.time() + 12.0
        while time.time() < deadline:
            try:
                chunk = sock.recv(4096)
                if chunk:
                    buf += chunk
                    if FLAG in buf and SIG_OK in buf and QSPI_OK in buf and CAPSULE_OK in buf:
                        break
            except socket.timeout:
                continue
        sock.close()

        text = buf.decode("ascii", "replace")
        print(text)
        if SIG_OK not in buf:
            print("smoke-signed-flight: signature not accepted", file=sys.stderr)
            return 1
        if QSPI_OK not in buf:
            print("smoke-signed-flight: missing QSPI check", file=sys.stderr)
            return 1
        if CAPSULE_OK not in buf:
            print("smoke-signed-flight: missing CAPSULE check", file=sys.stderr)
            return 1
        if FLAG not in buf:
            print("smoke-signed-flight: missing FLAG", file=sys.stderr)
            return 1
        print("smoke-signed-flight: PASS")
        return 0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())
