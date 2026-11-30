#!/usr/bin/env python3
"""AERO-02 — paczka organizatora (release/broken-trust-organizer.tar.gz).

Zawiera wszystko, czego organizator potrzebuje do wdrozenia i oceny zadania:
    README.md                      — opis zadania dla platformy,
    challenge/                     — 4 pliki uczestnika (identyczne jak ZIP),
    release/broken-trust.zip       — gotowa paczka uczestnika,
    src/                           — zrodla: regeneruja challenge/ i
                                     uruchamiaja bridge'a (make bridge-up),
    writeup/                       — pelne rozwiazanie + referencyjny solver.

SWIADOMIE WYLCZONE:
    dev/        — testy wewnetrzne i dokumentacja dev (niepotrzebne
                  organizatorowi; pelna analiza podatnosci jest w writeup/),
    .git/       — historia repozytorium,
    PROMPT2.txt — prompt spoza repozytorium (nigdy w paczkach),
    docs/       — wewnetrzne notatki planistyczne,
    src/build/  — artefakty regenerowane przez make (i src/chall),
    __pycache__/, *.pyc, *.sock — cache i pliki tymczasowe,
    release/*.tar.gz — sama paczka organizatora.

Tar jest deterministyczny (stale mtime/uid/gid, kolejnosc alfabetyczna).

Uruchamianie: python3 tools/make_organizer_package.py
              (lub make -C src organizer-package)
"""
import gzip
import hashlib
import os
from pathlib import Path
import tarfile
import sys

HERE = Path(__file__).resolve().parent
SRC = HERE.parent
ROOT = SRC.parent
RELEASE = ROOT / "release"
OUT = RELEASE / "broken-trust-organizer.tar.gz"

PARTICIPANT_FILES = ("chall", "groundstation.py", "run.sh", "README.md")

SRC_LAYOUT = {
    "src": ("Makefile", "chall.c", "Dockerfile", "docker-compose.yaml",
            ".dockerignore", "flag.txt"),
    "src/firmware": None,          # wszystkie zrodla: .c/.S/.h/.ld
    "src/firmware/include": None,
    "src/bridge/app": None,       # wszystkie .py
    "src/groundstation": ("groundstation.py", "run.sh"),
    "src/tools": None,            # wszystkie .py
}

TAR_MTIME = 1735689600  # 2025-01-01T00:00:00Z — stale, deterministyczne


def fail(msg):
    print("make_organizer_package: BLAD: %s" % msg)
    sys.exit(1)


def collect_files():
    """ Jawna whitelist plikow; zwraca liste (arcname, path). """
    files = []

    def add(path, arcname):
        if not path.is_file():
            fail("brak wymaganego pliku: %s" % path)
        files.append((arcname, path))

    add(ROOT / "README.md", "README.md")
    for name in PARTICIPANT_FILES:
        add(ROOT / "challenge" / name, "challenge/%s" % name)
    zip_path = RELEASE / "broken-trust.zip"
    if not zip_path.is_file():
        fail("brak release/broken-trust.zip — najpierw make dist")
    add(zip_path, "release/broken-trust.zip")
    for name in ("README.md", "solve.py"):
        add(ROOT / "writeup" / name, "writeup/%s" % name)

    for directory, names in SRC_LAYOUT.items():
        base = ROOT / directory
        if names is None:
            if base.name == "app" or base == ROOT / "src" / "tools":
                patterns = ("*.py",)
            else:
                patterns = ("*.c", "*.S", "*.h", "*.ld")
            found = sorted(p for pattern in patterns
                           for p in base.glob(pattern))
            if not found:
                fail("pusty katalog w whiteliscie: %s" % base)
            for path in found:
                add(path, "%s/%s" % (directory, path.name))
        else:
            for name in names:
                add(base / name, "%s/%s" % (directory, name))
    return files


def deterministic_tar(files):
    RELEASE.mkdir(parents=True, exist_ok=True)
    tmp_out = OUT.with_suffix(".tar.gz.tmp")
    with open(tmp_out, "wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as gz:
            with tarfile.open(fileobj=gz, mode="w", format=tarfile.GNU_FORMAT) as tar:
                for arcname, path in sorted(files):
                    info = tar.gettarinfo(str(path), arcname=arcname)
                    info.mtime = TAR_MTIME
                    info.uid = info.gid = 0
                    info.uname = info.gname = "root"
                    with open(path, "rb") as fh:
                        tar.addfile(info, fh)
    os.replace(tmp_out, OUT)


def audit(files):
    names = sorted(arc for arc, _ in files)
    for forbidden in ("dev/", ".git/", "PROMPT2", "docs/", "src/build/"):
        if any(n.startswith(forbidden) or forbidden in n for n in names):
            fail("w paczce znalazl sie wykluczony zasob: %s" % forbidden)
    for required in ("src/flag.txt", "writeup/solve.py", "src/Dockerfile",
                     "src/docker-compose.yaml", "src/Makefile",
                     "challenge/chall", "release/broken-trust.zip",
                     "README.md"):
        if required not in names:
            fail("w paczce brakuje: %s" % required)
    for name in names:
        if "__pycache__" in name or name.endswith((".pyc", ".sock")):
            fail("w paczce jest artefakt: %s" % name)
    return names


def main():
    files = collect_files()
    names = audit(files)
    deterministic_tar(files)
    digest = hashlib.sha256(OUT.read_bytes()).hexdigest()
    print("make_organizer_package OK: %s (%d B)"
          % (OUT.relative_to(ROOT), OUT.stat().st_size))
    print("  plikow: %d" % len(names))
    print("  sha256: %s" % digest)
    return 0


if __name__ == "__main__":
    sys.exit(main())