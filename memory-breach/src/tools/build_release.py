#!/usr/bin/env python3
"""AERO-03 — buduje paczke uczestnika release/memory-breach.zip.

Zawartosc (dokladnie): chall, groundstation.py, run.sh, server_url.txt,
README.md (+ MANIFEST.sha256). Zrodlo: src/groundstation + build/chall +
challenge/README.md (z repozytorium zadania).
"""
import hashlib
import os
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.normpath(os.path.join(HERE, ".."))
REPO = os.path.normpath(os.path.join(SRC, ".."))
REL = os.path.join(REPO, "release")

FILES = [
    (os.path.join(SRC, "build", "chall"), "chall"),
    (os.path.join(SRC, "groundstation", "groundstation.py"),
     "groundstation.py"),
    (os.path.join(SRC, "groundstation", "run.sh"), "run.sh"),
    (os.path.join(SRC, "groundstation", "server_url.txt"), "server_url.txt"),
    (os.path.join(REPO, "challenge", "README.md"), "README.md"),
]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    os.makedirs(REL, exist_ok=True)
    zip_path = os.path.join(REL, "memory-breach.zip")
    manifest = []
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for src_path, arcname in FILES:
            if not os.path.isfile(src_path):
                raise SystemExit("BRAK: %s (najpierw make -C src build)"
                                 % src_path)
            zf.write(src_path, arcname)
            manifest.append("%s  %s" % (sha256(src_path), arcname))
        zf.writestr("MANIFEST.sha256", "\n".join(manifest) + "\n")
    print("zapisano: %s" % zip_path)
    for line in manifest:
        print("  ", line)


if __name__ == "__main__":
    main()
