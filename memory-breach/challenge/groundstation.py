#!/usr/bin/env python3
"""AERO Groundstation 3.0 — stacja naziemna satelity AERO-CORE-03.

Do dzialania wystarczy biblioteka standardowa Pythona.

Warstwa protokolu LTCP/1 (Little Telecommand Protocol):
  * LtcpFrame         — model ramki,
  * LtcpCodec         — serializacja / deserializacja pelnych ramek,
  * LtcpStreamParser  — parser strumienia bajtow (odporny na uszkodzenia)
                        z warstwa tekstowa (linie ASCII na tym samym kanale).

Format ramki LTCP/1 (opisany rowniez w README paczki zadania):

    poz. 0    (2 bajty)  magic: 0x4C 0x54 ("LT")
    poz. 2    (1 bajt)   wersja: 0x01
    poz. 3    (1 bajt)   typ: 0x01=request, 0x02=response
    poz. 4    (2 bajty)  numer sekwencji (little-endian)
    poz. 6    (4 bajty)  Command ID (little-endian)
    poz. 10   (2 bajty)  dlugosc payloadu N (little-endian, N <= 256)
    poz. 12   (N bajtow) payload
    poz. 12+N (4 bajty)  CRC32 (little-endian) od wersji do konca payloadu

CRC-32/ISO-HDLC: polynomial 0xEDB88320 (reflected), initial 0xFFFFFFFF,
xorout 0xFFFFFFFF.
"""

import argparse
import os
import re
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zlib

# --- stale protokolu LTCP/1 ---

LTCP_MAGIC = b"LT"
LTCP_VERSION = 0x01
LTCP_REQUEST = 0x01
LTCP_RESPONSE = 0x02
LTCP_MAX_PAYLOAD = 256
LTCP_HEADER_SIZE = 12
LTCP_CRC_SIZE = 4
LTCP_MAX_FRAME_SIZE = LTCP_HEADER_SIZE + LTCP_MAX_PAYLOAD + LTCP_CRC_SIZE

# --- komendy AERO-CORE-03 (w pelni udokumentowane w README) ---

CMD_PING = 0x00000001
CMD_SYSTEM_STATUS = 0x00000002
CMD_READ_CONFIGURATION = 0x00000003
CMD_UPLOAD_MISSION_PROFILE = 0x00000004
CMD_SCUTTLE = 0x00000005

COMMAND_NAMES = {
    CMD_PING: "PING",
    CMD_SYSTEM_STATUS: "SYSTEM_STATUS",
    CMD_READ_CONFIGURATION: "READ_CONFIGURATION",
    CMD_UPLOAD_MISSION_PROFILE: "UPLOAD_MISSION_PROFILE",
    CMD_SCUTTLE: "SCUTTLE",
}

# --- statusy odpowiedzi (pierwszy bajt payloadu odpowiedzi) ---

LTCP_OK = 0x00
LTCP_ERR_UNKNOWN = 0x01
LTCP_ERR_BAD_LENGTH = 0x02
LTCP_ERR_BAD_STATE = 0x03
LTCP_ERR_INTERNAL = 0x04
LTCP_ERR_FORBIDDEN = 0x05

STATUS_NAMES = {
    LTCP_OK: "OK",
    LTCP_ERR_UNKNOWN: "ERR_UNKNOWN",
    LTCP_ERR_BAD_LENGTH: "ERR_BAD_LENGTH",
    LTCP_ERR_BAD_STATE: "ERR_BAD_STATE",
    LTCP_ERR_INTERNAL: "ERR_INTERNAL",
    LTCP_ERR_FORBIDDEN: "ERR_FORBIDDEN",
}

AUTODESTRUCT_MARKER = b"AUTODESTRUCT SEQUENCE ARMED"


def crc32(data):
    """CRC-32/ISO-HDLC (jak w PNG/ZIP)."""
    return zlib.crc32(data) & 0xFFFFFFFF


class LtcpError(ValueError):
    """Niepoprawna ramka LTCP/1."""


class LtcpFrame(object):
    """Ramka LTCP/1."""

    __slots__ = ("frame_type", "sequence", "command_id", "payload")

    def __init__(self, frame_type=LTCP_REQUEST, sequence=0, command_id=0,
                 payload=b""):
        self.frame_type = frame_type
        self.sequence = sequence
        self.command_id = command_id
        self.payload = bytes(payload)

    def __repr__(self):
        return ("LtcpFrame(type=0x%02x seq=%d cmd=0x%08x payload=%d)"
                % (self.frame_type, self.sequence, self.command_id,
                   len(self.payload)))


class LtcpCodec(object):
    """Serializacja i pelno-buforowa deserializacja ramek LTCP/1."""

    @staticmethod
    def build(frame):
        """Zwraca bajty ramki (naglowek + payload + CRC)."""
        payload = bytes(frame.payload)
        if len(payload) > LTCP_MAX_PAYLOAD:
            raise LtcpError("payload za dlugi: %d" % len(payload))
        body = (bytes((LTCP_VERSION, frame.frame_type))
                + struct.pack("<H", frame.sequence)
                + struct.pack("<I", frame.command_id)
                + struct.pack("<H", len(payload))
                + payload)
        return LTCP_MAGIC + body + struct.pack("<I", crc32(body))

    @staticmethod
    def parse(data):
        """Parsuje pelna ramke z bufora; rzucza LtcpError przy bledzie."""
        data = bytes(data)
        if len(data) < LTCP_HEADER_SIZE + LTCP_CRC_SIZE:
            raise LtcpError("ramka za krotka: %d" % len(data))
        if data[:2] != LTCP_MAGIC:
            raise LtcpError("zly magic")
        if data[2] != LTCP_VERSION:
            raise LtcpError("zla wersja: 0x%02x" % data[2])
        n = struct.unpack("<H", data[10:12])[0]
        if n > LTCP_MAX_PAYLOAD:
            raise LtcpError("payload za dlugi: %d" % n)
        if len(data) != LTCP_HEADER_SIZE + n + LTCP_CRC_SIZE:
            raise LtcpError("niespojna dlugosc ramki")
        body = data[2:LTCP_HEADER_SIZE + n]
        crc = struct.unpack("<I", data[LTCP_HEADER_SIZE + n:])[0]
        if crc != crc32(body):
            raise LtcpError("zle CRC")
        return LtcpFrame(data[3], struct.unpack("<H", data[4:6])[0],
                         struct.unpack("<I", data[6:10])[0],
                         data[LTCP_HEADER_SIZE:LTCP_HEADER_SIZE + n])


class LtcpStreamParser(object):
    """Parser strumienia bajtow LTCP/1 z warstwa tekstowa.

    Semantyka ramek: identyczna jak LtcpCodec.parse dla pelnych ramek;
    uszkodzone ramki sa ciche odrzucane, parser resynchronizuje sie od
    kolejnego bajtu. Bajty nalezace do tekstu ASCII (banner, komunikaty
    urzadzenia) trafiaja do bufora .text — z wyjatkiem bajtow cicho
    odrzuconych ramek.
    """

    _SCAN, _GOT_L, _HDR, _PAYLOAD, _CRC = range(5)
    _HDR_LEN = 10  # wersja..len, bez magic

    def __init__(self):
        self.text = bytearray()
        self._reset()

    def _reset(self):
        self._state = self._SCAN
        self._raw = bytearray()
        self._payload_len = 0
        self._pending = bytearray()

    def _flush_pending(self, keep_last=False):
        if keep_last and self._pending:
            self.text += self._pending[:-1]
            self._pending = bytearray(self._pending[-1:])
        else:
            self.text += self._pending
            self._pending = bytearray()

    def _resync(self, byte):
        if byte == 0x4C:
            self._flush_pending(keep_last=True)
            self._state = self._GOT_L
        else:
            self._flush_pending()
            self._state = self._SCAN

    def feed(self, byte):
        """Jeden bajt wejscia; zwraca bytes pelnej ramki albo None."""
        if self._state == self._SCAN:
            if byte == 0x4C:
                self._pending = bytearray([byte])
                self._state = self._GOT_L
            else:
                self.text.append(byte)
            return None

        self._pending.append(byte)

        if self._state == self._GOT_L:
            if byte == 0x54:
                self._state = self._HDR
                self._raw = bytearray()
                self._payload_len = 0
            elif byte == 0x4C:
                self._flush_pending(keep_last=True)
            else:
                self._flush_pending()
                self._state = self._SCAN
            return None

        self._raw.append(byte)

        if self._state == self._HDR:
            if len(self._raw) == 1 and byte != LTCP_VERSION:
                self._resync(byte)
                return None
            if len(self._raw) < self._HDR_LEN:
                return None
            self._payload_len = self._raw[8] | (self._raw[9] << 8)
            if self._payload_len > LTCP_MAX_PAYLOAD:
                self._resync(byte)
                return None
            self._state = (self._CRC if self._payload_len == 0
                           else self._PAYLOAD)
            return None

        if self._state == self._PAYLOAD:
            if len(self._raw) == self._HDR_LEN + self._payload_len:
                self._state = self._CRC
            return None

        total = self._HDR_LEN + self._payload_len + LTCP_CRC_SIZE
        if len(self._raw) < total:
            return None
        body_len = self._HDR_LEN + self._payload_len
        expected = crc32(bytes(self._raw[:body_len]))
        received = struct.unpack("<I", bytes(self._raw[body_len:total]))[0]
        frame = None
        if expected == received:
            frame = LTCP_MAGIC + bytes(self._raw[:total])
        # ramka ze zlym CRC: ciche odrzucenie (jak w urzadzeniu)
        self._state = self._SCAN
        self._pending = bytearray()
        self._raw = bytearray()
        self._payload_len = 0
        return frame


class QemuProcess(object):
    """Lokalna instancja satelity: QEMU (mps2-an385) + unix socket UART0.

    Cykl zycia: start() -> (polaczenie z sockiem) -> stop(); stop ZAWSZE
    zamyka proces i usuwa katalog tymczasowy (takze na wyjatku).
    """

    def __init__(self, chall, qemu_bin="qemu-system-arm", gdb_port=None):
        self._chall = chall
        self._qemu_bin = qemu_bin
        self._gdb_port = gdb_port
        self.process = None
        self.sock_path = None
        self._tmpdir = None

    def command(self):
        cmd = [self._qemu_bin, "-M", "mps2-an385",
               "-kernel", self._chall,
               "-display", "none", "-monitor", "none",
               "-chardev",
               "socket,id=uart0,path=%s,server=on,wait=on" % self.sock_path,
               "-serial", "chardev:uart0",
               "-serial", "null", "-serial", "null",
               "-serial", "null", "-serial", "null"]
        if self._gdb_port is not None:
            cmd += ["-gdb", "tcp::%d" % self._gdb_port]
        cmd += ["-no-reboot"]
        return cmd

    def start(self, timeout=10.0):
        if not os.path.isfile(self._chall):
            raise RuntimeError("brak firmware: %s" % self._chall)
        self._tmpdir = tempfile.mkdtemp(prefix="aero03-gs-")
        self.sock_path = os.path.join(self._tmpdir, "aero03-uart.sock")
        self.process = subprocess.Popen(
            self.command(), stdout=subprocess.DEVNULL,
            stderr=subprocess.STDOUT)
        deadline = time.time() + timeout
        while not os.path.exists(self.sock_path):
            if time.time() > deadline:
                self.stop()
                raise RuntimeError("QEMU nie utworzyl socketu w %ss" % timeout)
            if self.process.poll() is not None:
                self.stop()
                raise RuntimeError("QEMU zakonczyl sie kodem %d"
                                   % self.process.returncode)
            time.sleep(0.05)

    def stop(self):
        if self.process is not None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
            self.process = None
        if self._tmpdir is not None:
            import shutil
            shutil.rmtree(self._tmpdir, ignore_errors=True)
            self._tmpdir = None
            self.sock_path = None


class QemuTransport(object):
    """Transport lokalny: gniazdo unix do UART0 QEMU."""

    def __init__(self, chall, qemu_bin="qemu-system-arm", gdb_port=None):
        self._qemu = QemuProcess(chall, qemu_bin=qemu_bin, gdb_port=gdb_port)
        self._sock = None
        self._parser = LtcpStreamParser()
        self._frames = []
        self._lock = threading.Lock()
        self._reader = None

    def __enter__(self):
        self._qemu.start()
        deadline = time.time() + 10.0
        while True:
            try:
                self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                self._sock.connect(self._qemu.sock_path)
                break
            except (FileNotFoundError, ConnectionRefusedError):
                if time.time() > deadline:
                    self._qemu.stop()
                    raise
                time.sleep(0.05)
        self._sock.settimeout(0.05)
        self._reader = threading.Thread(target=self._reader_loop,
                                        daemon=True)
        self._reader.start()
        # czekamy na banner startowy (urzadzenie gotowe)
        deadline = time.time() + 10.0
        while time.time() < deadline:
            with self._lock:
                if b"LTCP/1 READY" in bytes(self._parser.text):
                    break
            time.sleep(0.05)
        return self

    def __exit__(self, *exc):
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
        self._qemu.stop()
        return False

    def _reader_loop(self):
        while True:
            try:
                chunk = self._sock.recv(4096)
            except socket.timeout:
                continue
            except OSError:
                return
            if not chunk:
                return
            with self._lock:
                for byte in chunk:
                    frame = self._parser.feed(byte)
                    if frame is not None:
                        self._frames.append(frame)

    # --- API uzywane przez shell ---

    def send(self, data):
        self._sock.sendall(bytes(data))

    def take_frames(self):
        with self._lock:
            frames = self._frames
            self._frames = []
            return frames

    def take_text(self):
        with self._lock:
            text = bytes(self._parser.text)
            del self._parser.text[:]
            return text

    def take_lines(self):
        return []  # linie (info/FLAG) istnieja tylko w trybie zdalnym

    def wait_response(self, timeout=1.5):
        deadline = time.time() + timeout
        while time.time() < deadline:
            frames = self.take_frames()
            if frames:
                return frames[0]
            time.sleep(0.02)
        return None


class BridgeTransport(object):
    """Transport zdalny: linie hex po TCP do bridge'a organizatora.

    Linie od '#' to komentarze informacyjne; linia "FLAG ..." to flaga.
    """

    def __init__(self, host, port, timeout=10.0):
        self._addr = (host, port)
        self._sock = socket.create_connection(self._addr, timeout=timeout)
        self._sock.settimeout(0.05)
        self._parser = LtcpStreamParser()  # nieuzywany; tekst = linie TCP
        self._frames = []
        self._lines = []
        self._lock = threading.Lock()
        self._reader = threading.Thread(target=self._reader_loop,
                                        daemon=True)
        self._reader.start()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        try:
            self._sock.close()
        except OSError:
            pass
        return False

    def _reader_loop(self):
        buf = bytearray()
        while True:
            try:
                chunk = self._sock.recv(4096)
            except socket.timeout:
                continue
            except OSError:
                return
            if not chunk:
                return
            buf += chunk
            while b"\n" in buf:
                line, _, rest = bytes(buf).partition(b"\n")
                buf = bytearray(rest)
                text = line.decode("ascii", "replace").strip()
                if not text:
                    continue
                if text.startswith("#"):
                    with self._lock:
                        self._lines.append(("info", text))
                    continue
                if text.startswith("FLAG "):
                    with self._lock:
                        self._lines.append(("flag", text))
                    continue
                try:
                    frame = LtcpCodec.parse(bytes.fromhex(text))
                except (ValueError, LtcpError):
                    with self._lock:
                        self._lines.append(("info", "# nieznana linia: %s"
                                            % text[:60]))
                    continue
                with self._lock:
                    self._frames.append(LtcpCodec.build(frame))

    # --- API uzywane przez shell ---

    def send(self, data):
        self._sock.sendall(bytes(data).hex().encode("ascii") + b"\n")

    def take_frames(self):
        with self._lock:
            frames = self._frames
            self._frames = []
            return frames

    def take_lines(self):
        with self._lock:
            lines = self._lines
            self._lines = []
            return lines

    def take_text(self):
        return ""  # tekst zyje w liniach (take_lines)

    def wait_response(self, timeout=1.5):
        deadline = time.time() + timeout
        while time.time() < deadline:
            frames = self.take_frames()
            if frames:
                return frames[0]
            time.sleep(0.02)
        return None


def parse_hex_arg(text):
    """Hex (dowolne spacje/przecinki/0x) -> bytes; None przy bledzie."""
    cleaned = re.sub(r"(^0[xX])|([\s,;])", "", text.strip())
    if not cleaned or len(cleaned) % 2 != 0:
        return None
    try:
        return bytes.fromhex(cleaned)
    except ValueError:
        return None


def parse_command_id(text):
    """ID dziesietnie lub hex (0x...); None przy bledzie."""
    text = text.strip()
    try:
        if text.lower().startswith("0x"):
            value = int(text, 16)
        else:
            value = int(text, 10)
    except ValueError:
        return None
    if not 0 <= value <= 0xFFFFFFFF:
        return None
    return value


def format_response(frame_bytes):
    """Czytelny opis ramki odpowiedzi."""
    try:
        frame = LtcpCodec.parse(frame_bytes)
    except LtcpError as exc:
        return "ramek ERROR: %s (%s)" % (exc, frame_bytes.hex())
    name = COMMAND_NAMES.get(frame.command_id,
                             "CMD_0x%08X" % frame.command_id)
    if not frame.payload:
        return "[%s] seq=%d pusty payload" % (name, frame.sequence)
    status = frame.payload[0]
    status_name = STATUS_NAMES.get(status, "STATUS_%d" % status)
    body = frame.payload[1:]
    lines = ["[%s] seq=%d status=0x%02x (%s)"
             % (name, frame.sequence, status, status_name)]
    if status == LTCP_OK and frame.command_id == CMD_PING:
        lines.append("  text: %s" % body.decode("ascii", "replace"))
    elif status == LTCP_OK and frame.command_id == CMD_SYSTEM_STATUS \
            and len(body) >= 21:
        mode, power, temp = body[0], struct.unpack("<H", body[1:3])[0], \
            struct.unpack("<h", body[3:5])[0]
        rx, tx, err, prof = struct.unpack("<IIII", body[5:21])
        lines.append("  mode=0x%02x power=%d%% temp=%dC" % (mode, power, temp))
        lines.append("  rx_frames=%d tx_frames=%d err_frames=%d "
                     "profiles=%d" % (rx, tx, err, prof))
    elif status == LTCP_OK and frame.command_id == CMD_READ_CONFIGURATION \
            and len(body) >= 2:
        cfg_len = struct.unpack("<H", body[0:2])[0]
        blob = body[2:2 + cfg_len]
        lines.append("  config_len=%d" % cfg_len)
        lines.append("  blob: %s" % blob.decode("ascii", "replace"))
    elif status == LTCP_OK and frame.command_id == CMD_UPLOAD_MISSION_PROFILE \
            and len(body) >= 4:
        lines.append("  accepted_len=%d"
                     % struct.unpack("<I", body[0:4])[0])
    elif body:
        printable = all(32 <= b < 127 for b in body)
        if printable:
            lines.append("  text: %s" % body.decode("ascii"))
        else:
            lines.append("  payload: %s" % body.hex())
    return "\n".join(lines)


class GroundstationShell(object):
    """Interaktywna stacja (identyczna w trybie lokalnym i zdalnym)."""

    HEADER = "AERO Groundstation 3.0"

    def __init__(self, transport, remote_addr=None):
        self.transport = transport
        self.remote_addr = remote_addr
        self._seq = 0x100
        self._stopping = False

    # --- pomocnicze ---

    def _next_seq(self):
        self._seq = (self._seq + 1) & 0xFFFF
        return self._seq

    def _print_text(self, text):
        for raw in bytes(text).splitlines():
            line = raw.decode("ascii", "replace").strip()
            if not line:
                continue
            if AUTODESTRUCT_MARKER.decode() in line:
                print(">>> %s" % line)
            else:
                print("| %s" % line)

    def _print_flag_lines(self):
        for kind, line in self.transport.take_lines():
            if kind == "flag":
                print("*** %s ***" % line)
            else:
                print("| %s" % line)

    def _exchange(self, command_id, payload=b"", timeout=2.0):
        """Wysyla request i czeka na odpowiedz; zwraca (frame|None)."""
        seq = self._next_seq()
        request = LtcpFrame(LTCP_REQUEST, seq, command_id, payload)
        self.transport.send(LtcpCodec.build(request))
        response = self.transport.wait_response(timeout)
        text = self.transport.take_text()
        if text:
            self._print_text(text)
        self._print_flag_lines()
        return response

    # --- komendy shell ---

    def cmd_ping(self, args):
        response = self._exchange(CMD_PING)
        print(format_response(response) if response
              else "brak odpowiedzi (timeout)")

    def cmd_status(self, args):
        response = self._exchange(CMD_SYSTEM_STATUS)
        print(format_response(response) if response
              else "brak odpowiedzi (timeout)")

    def cmd_config(self, args):
        response = self._exchange(CMD_READ_CONFIGURATION)
        print(format_response(response) if response
              else "brak odpowiedzi (timeout)")

    def cmd_upload(self, args, payload=None):
        if payload is None:
            if not args:
                print("uzycie: upload <hex>  (spacje dozwolone)")
                return
            payload = parse_hex_arg(" ".join(args))
            if payload is None:
                print("bledny hex profilu")
                return
        response = self._exchange(CMD_UPLOAD_MISSION_PROFILE, payload)
        if response is not None:
            print(format_response(response))
            return
        # brak odpowiedzi na UPLOAD: moze to byc potwierdzenie dzialania —
        # GS wyroznia komunikat sekwencji, jesli pojawil sie na kanale
        time.sleep(0.6)
        text = self.transport.take_text()
        if text:
            self._print_text(text)
        self._print_flag_lines()
        frames = self.transport.take_frames()
        if frames:
            print(format_response(frames[0]))
        else:
            print("brak odpowiedzi na UPLOAD (urzadzenie milczy)")

    def cmd_upload_file(self, args):
        if not args:
            print("uzycie: upload-file <path>")
            return
        path = args[0]
        try:
            with open(path, "rb") as fh:
                data = fh.read()
        except OSError as exc:
            print("blad odczytu: %s" % exc)
            return
        stripped = re.sub(rb"[\s,;]", b"", data.strip())
        if stripped.lower().startswith(b"0x"):
            stripped = stripped[2:]
        try:
            payload = bytes.fromhex(stripped.decode("ascii")) \
                if len(stripped) % 2 == 0 and re.fullmatch(
                    rb"[0-9a-fA-F]*", stripped) else data
        except (ValueError, UnicodeDecodeError):
            payload = data
        print("plik %s: %d bajtow profilu" % (path, len(payload)))
        self.cmd_upload(None, payload=payload)

    def cmd_scuttle(self, args):
        payload = b""
        if args:
            payload = parse_hex_arg(" ".join(args))
            if payload is None:
                print("bledny hex (nonce 16B + podpis 64B)")
                return
        response = self._exchange(CMD_SCUTTLE, payload)
        print(format_response(response) if response
              else "brak odpowiedzi (timeout)")

    def cmd_raw(self, args):
        if not args:
            print("uzycie: raw <command-id> [payload-hex]")
            return
        command_id = parse_command_id(args[0])
        if command_id is None:
            print("bledny command-id")
            return
        payload = b""
        if len(args) > 1:
            payload = parse_hex_arg(" ".join(args[1:]))
            if payload is None:
                print("bledny hex payloadu")
                return
        response = self._exchange(command_id, payload)
        print(format_response(response) if response
              else "brak odpowiedzi (timeout)")

    def cmd_help(self, args):
        print(self.help_text())

    def cmd_quit(self, args):
        self._stopping = True

    # --- petla ---

    def help_text(self):
        return (
            "Commands:\n"
            "  ping | status | config\n"
            "  upload <hex>              (dane profilu jako hex; spacje dozwolone)\n"
            "  upload-file <path>        (dane profilu z pliku: raw lub hex z 0x-)\n"
            "  scuttle [nonce+sig-hex]\n"
            "  raw <command-id> [payload-hex]\n"
            "  help | quit")

    def banner(self):
        device = ("remote %s:%d" % self.remote_addr
                  if self.remote_addr else "local")
        print(self.HEADER)
        print("Device: AERO-CORE-03 (%s)" % device)
        print()

    def run_line(self, line):
        parts = line.split()
        if not parts:
            return True
        cmd, args = parts[0].lower(), parts[1:]
        handlers = {
            "ping": self.cmd_ping,
            "status": self.cmd_status,
            "config": self.cmd_config,
            "upload": self.cmd_upload,
            "upload-file": self.cmd_upload_file,
            "scuttle": self.cmd_scuttle,
            "raw": self.cmd_raw,
            "help": self.cmd_help,
            "quit": self.cmd_quit,
        }
        handler = handlers.get(cmd)
        if handler is None:
            print("nieznana komenda: %s (help = lista komend)" % cmd)
            return True
        try:
            handler(args)
        except KeyboardInterrupt:
            print("(przerwano)")
        return not self._stopping

    def run(self):
        self.banner()
        while True:
            try:
                line = input("aero> ")
            except EOFError:
                break
            if not self.run_line(line):
                break


def resolve_remote_url(cli_value=None):
    """Kolejnosc: --remote > AERO_CORE_URL > server_url.txt."""
    if cli_value:
        return cli_value.strip()
    env = os.environ.get("AERO_CORE_URL")
    if env and env.strip():
        return env.strip()
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "server_url.txt")
    if os.path.isfile(path):
        with open(path, "r", encoding="utf-8") as fh:
            value = fh.read().strip()
        if value:
            return value
    return None


def parse_remote(remote):
    host, sep, port = remote.partition(":")
    if not sep or not port.isdigit():
        raise ValueError("remote format: HOST:PORT (got %r)" % remote)
    return host, int(port)


def main(argv=None):
    script_dir = os.path.dirname(os.path.abspath(__file__))
    parser = argparse.ArgumentParser(
        prog="groundstation.py",
        description="AERO Groundstation — stacja naziemna AERO-CORE-03")
    parser.add_argument("--chall", default=os.path.join(script_dir, "chall"),
                        help="sciezka firmware ELF (tryb lokalny)")
    parser.add_argument("--remote", nargs="?", const="", default=None,
                        help="polacz z instancja organizatora; HOST:PORT "
                             "bezposrednio albo z AERO_CORE_URL/server_url.txt")
    parser.add_argument("--gdb", dest="gdb_port", nargs="?", const=1234,
                        default=None, type=int,
                        help="(tylko lokalnie) dodaj QEMU -gdb tcp::PORT "
                             "(domyslnie 1234)")
    parser.add_argument("--eval", dest="eval_cmds", default=None,
                        help="komendy rozdzielone srednikami "
                             "(tryb nieinteraktywny)")
    args = parser.parse_args(argv)

    lines = None
    if args.eval_cmds:
        lines = [ln for ln in (x.strip() for x in args.eval_cmds.split(";"))
                 if ln]

    if args.gdb_port is not None and args.remote is not None:
        print("ERROR: --gdb jest dostepne tylko w trybie lokalnym",
              file=sys.stderr)
        return 2

    if args.remote is not None:
        remote = resolve_remote_url(args.remote or None)
        if remote is None:
            print("ERROR: --remote wymaga HOST:PORT, AERO_CORE_URL "
                  "lub server_url.txt", file=sys.stderr)
            return 2
        try:
            host, port = parse_remote(remote)
        except ValueError as exc:
            print("ERROR: %s" % exc, file=sys.stderr)
            return 2
        with BridgeTransport(host, port) as transport:
            shell = GroundstationShell(transport, remote_addr=(host, port))
            if lines is None:
                shell.run()
            else:
                for ln in lines:
                    if not shell.run_line(ln):
                        break
        return 0

    if not os.path.isfile(args.chall):
        print("ERROR: brak firmware: %s" % args.chall, file=sys.stderr)
        return 2
    if args.gdb_port is not None:
        print("GDB: QEMU nasluchuje gdbstub na tcp::%d (urzadzenie pracuje)"
              % args.gdb_port)
        print("GDB: podlacz: arm-none-eabi-gdb chall -> "
              "target remote localhost:%d" % args.gdb_port)
    with QemuTransport(args.chall, gdb_port=args.gdb_port) as transport:
        shell = GroundstationShell(transport)
        if lines is None:
            shell.run()
        else:
            for ln in lines:
                if not shell.run_line(ln):
                    break
    return 0


if __name__ == "__main__":
    sys.exit(main())
