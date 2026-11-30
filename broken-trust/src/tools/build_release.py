#!/usr/bin/env python3
"""AERO-02 — budowanie paczki uczestnika (release/broken-trust.zip).

Paczka zawiera DOKLADNIE cztery pliki z challenge/:
    chall, groundstation.py, run.sh, README.md
(jawna whitelist — dodatkowy plik w challenge/ jest bledem wydania).

Przed spakowaniem:
  * challenge/ musi zawierac dokładnie te 4 pliki,
  * chall: ELF ARM, bez stringa "zeroday",
  * zaden plik nie zawiera wartosci flagi (src/flag.txt) ani "zeroday{",
  * groundstation.py kompiluje sie, run.sh przechodzi sh -n.

ZIP jest deterministyczny (stale metadane), run.sh zachowuje bit +x.

Uruchamianie: python3 tools/build_release.py  (lub make -C src dist)
"""
import hashlib
import os
from pathlib import Path
import py_compile
import subprocess
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
SRC = HERE.parent
ROOT = SRC.parent
CHALLENGE = ROOT / "challenge"
RELEASE = ROOT / "release"
OUT = RELEASE / "broken-trust.zip"
FLAG_FILE = SRC / "flag.txt"

PARTICIPANT_FILES = ("chall", "groundstation.py", "run.sh", "README.md")
ZIP_TIMESTAMP = (2026, 1, 1, 0, 0, 0)  # stale, deterministyczne metadane


def fail(msg):
    print("build_release: BLAD: %s" % msg)
    sys.exit(1)


def audit_file(path, name, flag):
    data = path.read_bytes()
    if not data:
        fail("%s jest pusty" % name)
    # README opisuje PUBLICZNY format flagi (`zeroday{...}`) — to nie
    # sekret; realna wartosc flagi jest zakazana wszedzie, a string "zeroday{"
    # poza README moglby byc wyciekiem szablonu.
    if not name.endswith("README.md") and b"zeroday{" in data:
        fail("%s zawiera string 'zeroday{'" % name)
    if flag and flag in data:
        fail("%s zawiera wartosc flagi" % name)
    return data


def main():
    RELEASE.mkdir(parents=True, exist_ok=True)
    flag = FLAG_FILE.read_bytes().strip() if FLAG_FILE.is_file() else b""
    if not flag:
        fail("brak src/flag.txt — nie da sie wykonac audytu sekretow")

    entries = sorted(p.name for p in CHALLENGE.iterdir())
    if entries != sorted(PARTICIPANT_FILES):
        fail("challenge/ zawiera %r — wymagane DOKLADNIE %r"
             % (entries, sorted(PARTICIPANT_FILES)))

    for name in PARTICIPANT_FILES:
        path = CHALLENGE / name
        if not path.is_file():
            fail("brak pliku %s w challenge/" % name)
        audit_file(path, "challenge/%s" % name, flag)

    chall = (CHALLENGE / "chall").read_bytes()
    if not chall.startswith(b"\x7fELF"):
        fail("challenge/chall nie jest plikiem ELF")
    if b"zeroday" in chall:
        fail("challenge/chall zawiera string 'zeroday'")

    with tempfile.TemporaryDirectory(prefix="aero02-relcheck-") as tmp:
        tmp_path = Path(tmp)
        py_compile.compile(str(CHALLENGE / "groundstation.py"),
                           cfile=str(tmp_path / "gs.pyc"), doraise=True)
        proc = subprocess.run(["/bin/sh", "-n", str(CHALLENGE / "run.sh")],
                              capture_output=True)
        if proc.returncode != 0:
            fail("run.sh ma blad skladniowy: %s" % proc.stderr.decode())

    tmp_out = OUT.with_suffix(".zip.tmp")
    with zipfile.ZipFile(tmp_out, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in PARTICIPANT_FILES:
            info = zipfile.ZipInfo(name, date_time=ZIP_TIMESTAMP)
            mode = 0o755 if name == "run.sh" else 0o644
            info.external_attr = (mode << 16) | 0o100000
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3  # unix
            zf.writestr(info, (CHALLENGE / name).read_bytes())
    os.replace(tmp_out, OUT)

    digest = hashlib.sha256(OUT.read_bytes()).hexdigest()
    size = OUT.stat().st_size
    print("build_release OK: %s (%d B)" % (OUT.relative_to(ROOT), size))
    print("  zawartosc: %s" % ", ".join(PARTICIPANT_FILES))
    print("  sha256: %s" % digest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
