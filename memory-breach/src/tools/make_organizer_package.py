#!/usr/bin/env python3
"""AERO-03 — paczka dla organizatora (11 + ZALOZENIA par. 11).

release/memory-breach-organizer.zip zawiera DOKLADNIE:
    memory-breach-organizer/
      README.md            (opis zadania — korzen repo zadania)
      HARDENING-VERIFICATION.md (wyniki i ograniczenia weryfikacji)
      challenge/           (pliki uczestnika, jak w memory-breach.zip)
      release/memory-breach.zip
      src/                 (caly, oprocz build/) — odtwarza firmware i serwer
      writeup/             (oficjalne rozwiazanie + solver)

NIE zawiera: .git, dev/ (wewnetrzne QA), logow, cache, backupow,
materiaow innych zadan.
"""
import os
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.normpath(os.path.join(HERE, ".."))
REPO = os.path.normpath(os.path.join(SRC, ".."))
REL = os.path.join(REPO, "release")
OUT = os.path.join(REL, "memory-breach-organizer.zip")
ROOT = "memory-breach-organizer"

INCLUDE_DIRS = ["challenge", "writeup"]
INCLUDE_FILES = ["README.md", "HARDENING-VERIFICATION.md"]
SRC_EXCLUDE_PARTS = {"build", "__pycache__"}


def add_src(zf):
    src_root = os.path.join(REPO, "src")
    for dirpath, dirnames, filenames in os.walk(src_root):
        dirnames[:] = [d for d in dirnames if d not in SRC_EXCLUDE_PARTS]
        for fname in filenames:
            if fname.endswith(".pyc"):
                continue
            full = os.path.join(dirpath, fname)
            arc = os.path.join(
                ROOT, "src",
                os.path.relpath(full, src_root))
            zf.write(full, arc)


def main():
    os.makedirs(REL, exist_ok=True)
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as zf:
        for d in INCLUDE_DIRS:
            droot = os.path.join(REPO, d)
            for dirpath, dirnames, filenames in os.walk(droot):
                dirnames[:] = [x for x in dirnames
                               if x not in ("__pycache__", ".pytest_cache")]
                for fname in filenames:
                    if fname.endswith(".pyc"):
                        continue
                    full = os.path.join(dirpath, fname)
                    if os.path.dirname(full) == droot and fname == "chall":
                        continue  # duplikat binarki jest w zipie uczestnika
                    arc = os.path.join(
                        ROOT, d, os.path.relpath(full, droot))
                    zf.write(full, arc)
        for f in INCLUDE_FILES:
            zf.write(os.path.join(REPO, f), os.path.join(ROOT, f))
        add_src(zf)
        zf.write(os.path.join(REL, "memory-breach.zip"),
                 os.path.join(ROOT, "release", "memory-breach.zip"))
    size = os.path.getsize(OUT)
    print("zapisano: %s (%.1f KiB)" % (OUT, size / 1024.0))


if __name__ == "__main__":
    main()
