#!/usr/bin/env python3
"""AERO-03 — audyt paczki uczestnika release/memory-breach.zip (11.6).

Sprawdzenia:
  1. zawartosc zipsa = DOKLADNIE oczekiwany zbior plikow,
  2. sha256 chall w paczce == src/build/chall (bit w bit jak serwer),
  3. MANIFEST.sha256 zgodny z plikami,
  4. strings chall: brak sekretow/flagi/tresci innych zadan,
  5. audyt plikow uczestnika: brak wskazowek-rozwiazania i flagi,
  6. (--e2e) uruchomienie z paczki: GS lokalnie ping/status + pelny
     exploit ret2win z wylaczonej paczki (fresh QEMU).
"""
import argparse
import hashlib
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.normpath(os.path.join(HERE, ".."))
REPO = os.path.normpath(os.path.join(SRC, ".."))
ZIP_PATH = os.path.join(REPO, "release", "memory-breach.zip")
BUILD_CHALL = os.path.join(SRC, "build", "chall")

EXPECTED = {"chall", "groundstation.py", "run.sh", "server_url.txt",
            "README.md", "MANIFEST.sha256"}

# UWAGA: token AERO3:SCUTTLE:ARMED JEST w binarce z definicji (scuttle_sequence
# wysyla go na UART1) — nie jest sekretem ani skrotiem; znajomosc tokenu nie
# umozliwia zdobycia flagi bez realnego przejecia wykonania.
FORBIDDEN_STRINGS = (
    b"zeroday{", b"FACTORY", b"C0FFEE", b"COUNTERSIGN",
    b"AERO-RELAY", b"BEGIN KEY", b"BEGIN PRIVATE",)
# format flagi (zeroday{...}) jest Jawny dla uczestnikow; zakazana
# jest RZECZYWISTA wartosc (dlugie, realistyczne sufiksy) oraz slowa
# zdradzajace klase podatnosci
PARTICIPANT_FORBIDDEN_WORDS = (
    "AERO3:SCUTTLE", "ret2win", "overflow", "OFFSET_TO_LR",
    "stack-buffer", "SCUTTLE_SEQ_ADDR",)
PARTICIPANT_FLAG_RE = re.compile(r"zeroday\{[A-Za-z0-9_-]{8,}\}")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def check_zip_contents(tmpdir):
    with zipfile.ZipFile(ZIP_PATH) as zf:
        names = set(zf.namelist())
        assert names == EXPECTED, (names, EXPECTED)
        zf.extractall(tmpdir)
    print("OK: zawartosc paczki = oczekiwany zbior (%d plikow)" % len(names))


def check_hashes(tmpdir):
    in_pkg = sha256_file(os.path.join(tmpdir, "chall"))
    built = sha256_file(BUILD_CHALL)
    assert in_pkg == built, "chall w paczce != src/build/chall"
    manifest = {}
    with open(os.path.join(tmpdir, "MANIFEST.sha256"), "r",
              encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                digest, _, name = line.partition("  ")
                manifest[name] = digest
    assert manifest.get("chall") == in_pkg, "MANIFEST niezgodny dla chall"
    for name in ("groundstation.py", "run.sh", "server_url.txt", "README.md"):
        assert manifest.get(name) == sha256_file(
            os.path.join(tmpdir, name)), name
    print("OK: sha256 chall zgodny (paczka == build == MANIFEST)")


def check_strings(tmpdir):
    data = open(os.path.join(tmpdir, "chall"), "rb").read()
    for needle in FORBIDDEN_STRINGS:
        assert needle not in data, "ZAKAZANY STRING w chall: %r" % needle
    print("OK: strings chall — brak sekretow/flagi/tresci innych zadan")


def check_participant_files(tmpdir):
    for name in ("groundstation.py", "run.sh", "server_url.txt", "README.md"):
        path = os.path.join(tmpdir, name)
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            content = fh.read().lower()
        for word in PARTICIPANT_FORBIDDEN_WORDS:
            assert word.lower() not in content, (name, word)
        assert not PARTICIPANT_FLAG_RE.search(content), \
            (name, "wykryto wartosc flagi")
    print("OK: pliki uczestnika bez wskazowek-rozwiazania i flagi")


def check_e2e_from_package(tmpdir):
    gs = os.path.join(tmpdir, "groundstation.py")
    chall = os.path.join(tmpdir, "chall")
    # 1) podstawowe komendy przez GS z paczki
    proc = subprocess.run(
        [sys.executable, gs, "--chall", chall,
         "--eval", "ping; status; config"],
        capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr
    for expected in ("text: PONG", "power=88%", "config_len=125"):
        assert expected in proc.stdout, expected
    # 2) pelny exploit z paczki (fresh QEMU)
    payload = b"A" * 76 + struct.pack("<I", 0x6C0 | 1)
    proc = subprocess.run(
        [sys.executable, gs, "--chall", chall,
         "--eval", "upload %s" % payload.hex()],
        capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr
    assert ">>> AUTODESTRUCT SEQUENCE ARMED" in proc.stdout, proc.stdout
    assert "CORE TERMINATED" in proc.stdout
    print("OK: e2e z wylaczonej paczki (komendy + exploit ret2win)")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--e2e", action="store_true",
                        help="uruchom GS i exploit wylacznie z paczki")
    args = parser.parse_args()

    assert os.path.isfile(ZIP_PATH), "brak paczki (make -C src dist)"
    tmpdir = tempfile.mkdtemp(prefix="aero03-relcheck-")
    try:
        check_zip_contents(tmpdir)
        check_hashes(tmpdir)
        check_strings(tmpdir)
        check_participant_files(tmpdir)
        if args.e2e:
            check_e2e_from_package(tmpdir)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    print("== verify_release OK ==")
    return 0


if __name__ == "__main__":
    sys.exit(main())
