#!/usr/bin/env python3
"""AERO-02 — audyt paczki uczestnika (release/broken-trust.zip).

Kontrola PO ROZPAKOWANIU do swiezego katalogu tymczasowego:
  1. Zawartosc: DOKLADNIE chall, groundstation.py, run.sh, README.md
     (zadnych dodatkowych plikow/katalogow), run.sh z bitem +x.
  2. Sekrety: brak wartosci flagi i "zeroday{" w kazdym pliku,
     brak "zeroday" w ogole w chall; brak sciezek dev/, writeup/, .git/.
  3. Identycznosc: sha256(chall z paczki) == sha256(src/build/chall)
     (binarka uczestnika == binarka serwerowa bridge'a).
  4. Dzialanie LOKALNE: run.sh z paczki + groundstation.py z paczki,
     pelny lancuch treningowy (exploit -> EXPORT -> archiwum), bez flagi.
  5. Dzialanie ZDALNE: groundstation.py z paczki kontra bridge z repo
     (FIRMWARE = chall z paczki, FLAG_FILE = src/flag.txt): pelny exploit,
     dokladnie jedna linia FLAG zgodna z src/flag.txt; w logach bridge'a
     brak flagi.
  6. Cleanup: procesy run.sh/bridge bez sierot QEMU, katalogi tymczasowe
     usuwane.

Uruchamianie: python3 tools/verify_release.py  (lub make -C src dist-check)
"""
import hashlib
import os
from pathlib import Path
import py_compile
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import zipfile

HERE = Path(__file__).resolve().parent
SRC = HERE.parent
ROOT = SRC.parent
ZIP = ROOT / "release" / "broken-trust.zip"
FLAG_FILE = SRC / "flag.txt"
GS_LOCAL_CHAIN = ("ping; open; auth-begin service; auth-confirm; suspend; "
                  "resume; status; export")
GS_REMOTE_CHAIN = "open; auth-begin service; suspend; resume; status; export"


def fail(msg):
    print("verify_release: BLAD: %s" % msg)
    sys.exit(1)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_listener(port, deadline=20.0):
    """Czeka na wiersz LISTEN w /proc/net/tcp (bez laczenia sie — pierwsze
    polaczenie uruchamia QEMU w trybie wait=on)."""
    address = "0100007F:%04X" % port
    end = time.monotonic() + deadline
    while time.monotonic() < end:
        rows = Path("/proc/net/tcp").read_text().splitlines()[1:]
        if any(row.split()[1] == address and row.split()[3] == "0A"
               for row in rows):
            return
        time.sleep(0.02)
    fail("run.sh z paczki nie otworzyl nasluchu TCP (port %d)" % port)


def wait_tcp(host, port, deadline=20.0):
    end = time.monotonic() + deadline
    while time.monotonic() < end:
        try:
            with socket.create_connection((host, port), timeout=1.0):
                return
        except OSError:
            time.sleep(0.1)
    fail("usluga %s:%d nie wstala" % (host, port))


def gs_eval(gs_path, args, chain, timeout=40):
    return subprocess.run(
        [sys.executable, str(gs_path), *args, "--eval", chain],
        capture_output=True, text=True, timeout=timeout)


def stop_process(proc, name):
    if proc is None or proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
    out = subprocess.run(["pgrep", "-P", str(proc.pid)],
                         capture_output=True, text=True)
    children = [int(p) for p in out.stdout.split()]
    end = time.monotonic() + 3
    while children and time.monotonic() < end:
        children = [p for p in children if Path("/proc/%d" % p).exists()]
        if not children:
            break
        time.sleep(0.05)
    if children:
        fail("proces %s pozostawil sieroty: %s" % (name, children))


def main():
    if not ZIP.is_file():
        fail("brak %s — najpierw make dist" % ZIP.relative_to(ROOT))
    flag = FLAG_FILE.read_bytes().strip()
    if not flag:
        fail("brak src/flag.txt")
    flag_text = flag.decode("ascii")

    with tempfile.TemporaryDirectory(prefix="aero02-distcheck-") as tmp:
        work = Path(tmp)
        with zipfile.ZipFile(ZIP) as zf:
            names = sorted(zf.namelist())
            if names != sorted(("chall", "groundstation.py", "run.sh",
                                "README.md")):
                fail("paczka zawiera %r — wymagane DOKLADNIE 4 pliki" % names)
            zf.extractall(work)

        # --- audyt sekretow i tresci ---
        for path in sorted(work.iterdir()):
            data = path.read_bytes()
            # README dokumentuje PUBLICZNY format flagi (`zeroday{...}`)
            if path.name != "README.md" and b"zeroday{" in data:
                fail("%s zawiera 'zeroday{'" % path.name)
            if flag in data:
                fail("%s zawiera wartosc flagi" % path.name)
            for forbidden in (b"dev/tests", b"writeup", b".git/",
                              b"__pycache__", b"src/flag", b"FLAG_FILE"):
                if forbidden in data:
                    fail("%s zawiera %r (wyciek struktury repo)"
                         % (path.name, forbidden))
        chall = (work / "chall").read_bytes()
        if b"zeroday" in chall:
            fail("chall zawiera 'zeroday'")
        if not chall.startswith(b"\x7fELF"):
            fail("chall nie jest ELF")

        # --- uprawnienia ---
        with zipfile.ZipFile(ZIP) as zf:
            mode = (zf.getinfo("run.sh").external_attr >> 16) & 0o777
        if mode & 0o111 != 0o111:
            fail("run.sh w paczce nie jest wykonywalny (mode %o)" % mode)

        # --- identycznosc binarki lokalnej i serwerowej ---
        built = (SRC / "build" / "chall").read_bytes()
        if hashlib.sha256(chall).hexdigest() != \
                hashlib.sha256(built).hexdigest():
            fail("chall z paczki != src/build/chall (rozne binarki!)")
        py_compile.compile(str(work / "groundstation.py"),
                           cfile=str(work / "gs.pyc"), doraise=True)
        print("verify_release: zawartosc + sekrety + identycznosc OK")

        # --- dzialanie LOKALNE po rozpakowaniu ---
        port = free_port()
        log = tempfile.TemporaryFile()
        runner = subprocess.Popen(
            ["/bin/sh", str(work / "run.sh"), "--port", str(port)],
            cwd="/tmp", stdout=log, stderr=log)
        try:
            wait_listener(port)
            result = gs_eval(work / "groundstation.py",
                             ["--port", str(port)], GS_LOCAL_CHAIN)
            if result.returncode != 0:
                fail("lokalny GS z paczki zakonczyl sie %d: %s"
                     % (result.returncode, result.stderr[-400:]))
            for marker in ("PONG", "AERO-RELAY-02", "COUNTERSIGN REQUIRED",
                           "archive (192 B)", "trening"):
                if marker not in result.stdout:
                    fail("lokalny GS: brak markera %r" % marker)
            if "zeroday{" in result.stdout:
                fail("lokalny GS wydrukowal flage (lokalnie nie istnieje!)")
        finally:
            stop_process(runner, "run.sh")
            log.close()
        print("verify_release: dzialanie lokalne z paczki OK "
              "(exploit treningowy, archiwum 192 B, zero flagi)")

        # --- dzialanie ZDALNE: GS z paczki kontra bridge z repo ---
        port = free_port()
        bridge_tmp = tempfile.mkdtemp(prefix="aero02-verify-bridge-")
        bridge_log_path = Path(bridge_tmp) / "bridge.log"
        env = dict(os.environ)
        env.update({
            "BRIDGE_HOST": "127.0.0.1",
            "BRIDGE_PORT": str(port),
            "FLAG_FILE": str(FLAG_FILE),
            "FIRMWARE": str(work / "chall"),
            "MAX_SESSIONS": "2",
            "IDLE_TIMEOUT": "60",
            "HARD_TIMEOUT": "120",
            "TMPDIR": bridge_tmp,
        })
        with open(bridge_log_path, "w") as log_fh:
            bridge = subprocess.Popen(
                [sys.executable, "-u", "-m", "bridge.app.main"],
                cwd=str(SRC), env=env, stdout=log_fh,
                stderr=subprocess.STDOUT)
        try:
            wait_tcp("127.0.0.1", port)
            result = gs_eval(work / "groundstation.py",
                             ["--remote", "127.0.0.1:%d" % port],
                             GS_REMOTE_CHAIN)
            if result.returncode != 0:
                fail("zdalny GS z paczki zakonczyl sie %d: %s"
                     % (result.returncode, result.stderr[-400:]))
            flag_lines = [line for line in result.stdout.splitlines()
                          if line.startswith("*** FLAG ")]
            if len(flag_lines) != 1:
                fail("zdalny GS: liczba linii FLAG != 1 (%r)" % flag_lines)
            if flag_lines[0] != "*** FLAG %s ***" % flag_text:
                fail("zdalny GS: flaga niezgodna z src/flag.txt: %r"
                     % flag_lines[0])
            if "archive (192 B)" not in result.stdout:
                fail("zdalny GS: brak potwierdzenia eksportu archiwum")
        finally:
            stop_process(bridge, "bridge")
        bridge_log = bridge_log_path.read_text()
        shutil.rmtree(bridge_tmp, ignore_errors=True)
        if flag_text in bridge_log:
            fail("log bridge'a zawiera flage")
        print("verify_release: dzialanie zdalne z paczki OK "
              "(1x FLAG zgodna z src/flag.txt, zero flagi w logach)")

    print("verify_release: WSZYSTKIE KONTROLE OK — paczka gotowa do wydania")
    return 0


if __name__ == "__main__":
    sys.exit(main())