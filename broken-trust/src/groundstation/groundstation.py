#!/usr/bin/env python3
"""AERO Groundstation 2.0 — stacja naziemna modulu AERO-RELAY-02.

Do dzialania wystarczy biblioteka standardowa Pythona.

Warstwa protokolu LTCP/1 (Little Telecommand Protocol):
  * LtcpFrame         — model ramki,
  * LtcpCodec         — serializacja / deserializacja pelnych ramek,
  * LtcpStreamParser  — parser strumienia bajtow (odporny na uszkodzenia).

Format ramki LTCP/1 (opisany rowniez w README paczki zadania):

    offset 0    (2 bajty)  magic: 0x4C 0x54 ("LT")
    offset 2    (1 bajt)   wersja: 0x01
    offset 3    (1 bajt)   typ: 0x01=request, 0x02=response
    offset 4    (2 bajty)  numer sekwencji (little-endian)
    offset 6    (4 bajty)  Command ID (little-endian)
    offset 10   (2 bajty)  dlugosc payloadu N (little-endian, N <= 256)
    offset 12   (N bajtow) payload
    offset 12+N (4 bajty)  CRC32 (little-endian) od wersji do konca payloadu

CRC-32/ISO-HDLC: polynomial 0xEDB88320 (reflected), initial 0xFFFFFFFF,
xorout 0xFFFFFFFF.
"""

import struct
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

# --- statusy odpowiedzi (pierwszy bajt payloadu odpowiedzi) ---

LTCP_OK = 0x00
LTCP_ERR_UNKNOWN = 0x01
LTCP_ERR_BAD_LENGTH = 0x02
LTCP_ERR_BAD_STATE = 0x03
LTCP_ERR_INTERNAL = 0x04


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
        """Parsuje pelna ramke z bufora; rzuc LtcpError przy bledzie."""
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
            raise LtcpError("niespojna dlugosc ramki: %d != %d"
                            % (len(data), LTCP_HEADER_SIZE + n + LTCP_CRC_SIZE))
        body = data[2:LTCP_HEADER_SIZE + n]
        crc_rx = struct.unpack("<I", data[LTCP_HEADER_SIZE + n:
                                           LTCP_HEADER_SIZE + n + LTCP_CRC_SIZE])[0]
        if crc32(body) != crc_rx:
            raise LtcpError("zle CRC")
        return LtcpFrame(frame_type=data[3],
                         sequence=struct.unpack("<H", data[4:6])[0],
                         command_id=struct.unpack("<I", data[6:10])[0],
                         payload=data[LTCP_HEADER_SIZE:LTCP_HEADER_SIZE + n])


class LtcpStreamParser(object):
    """Parser strumieniowy LTCP/1 z odzyskiwaniem synchronizacji.

    Semantyka jak w firmware: uszkodzone ramki (zla wersja, za dlugi
    payload, zle CRC) sa cicho odrzucane i parser wraca do skanowania
    sekwencji magic od kolejnego bajtu.
    """

    _ST_MAGIC_L, _ST_MAGIC_T, _ST_HDR, _ST_PAYLOAD, _ST_CRC = range(5)
    _HDR_LEN = 10  # wersja, typ, seq, cmd, len (bez magic)

    def __init__(self):
        self._state = self._ST_MAGIC_L
        self._raw = bytearray()
        self._payload_len = 0

    def _resync(self, byte):
        self._raw = bytearray()
        self._payload_len = 0
        if byte == LTCP_MAGIC[0]:
            self._state = self._ST_MAGIC_T
        else:
            self._state = self._ST_MAGIC_L

    def feed(self, byte):
        """Podaje jeden bajt strumienia.

        Zwraca LtcpFrame po zakonczeniu poprawnej ramki, None w innych
        przypadkach (potrzeba wiecej bajtow albo ramke odrzucono).
        """
        if self._state == self._ST_MAGIC_L:
            if byte == LTCP_MAGIC[0]:
                self._state = self._ST_MAGIC_T
            return None
        if self._state == self._ST_MAGIC_T:
            if byte == LTCP_MAGIC[1]:
                self._state = self._ST_HDR
                self._raw = bytearray()
                self._payload_len = 0
            elif byte == LTCP_MAGIC[0]:
                pass  # 'L' moze rozpoczac nowa ramke
            else:
                self._state = self._ST_MAGIC_L
            return None

        self._raw.append(byte)

        if self._state == self._ST_HDR:
            if len(self._raw) == 1 and byte != LTCP_VERSION:
                self._resync(byte)
                return None
            if len(self._raw) < self._HDR_LEN:
                return None
            self._payload_len = (self._raw[8] | (self._raw[9] << 8))
            if self._payload_len > LTCP_MAX_PAYLOAD:
                self._resync(byte)
                return None
            if self._payload_len == 0:
                self._state = self._ST_CRC
            else:
                self._state = self._ST_PAYLOAD
            return None

        if self._state == self._ST_PAYLOAD:
            if len(self._raw) == self._HDR_LEN + self._payload_len:
                self._state = self._ST_CRC
            return None

        # _ST_CRC
        if len(self._raw) < self._HDR_LEN + self._payload_len + LTCP_CRC_SIZE:
            return None
        body_len = self._HDR_LEN + self._payload_len
        expected = crc32(bytes(self._raw[:body_len]))
        received = (self._raw[body_len]
                    | (self._raw[body_len + 1] << 8)
                    | (self._raw[body_len + 2] << 16)
                    | (self._raw[body_len + 3] << 24))
        frame = None
        if expected == received:
            frame = LtcpFrame(
                frame_type=self._raw[1],
                sequence=self._raw[2] | (self._raw[3] << 8),
                command_id=(self._raw[4] | (self._raw[5] << 8)
                            | (self._raw[6] << 16)
                            | (self._raw[7] << 24)),
                payload=bytes(self._raw[self._HDR_LEN:body_len]))
        self._state = self._ST_MAGIC_L
        self._raw = bytearray()
        self._payload_len = 0
        return frame

# ======================================================================
# Independent TCP clients: local UART and organizer's hex-line bridge
# ======================================================================
import argparse
from collections import deque
import socket
import sys
import time


class BridgeTransportError(RuntimeError):
    """Readable connection/instance error."""


class TcpTransport:
    """Binary LTCP client for independently started local QEMU."""
    def __init__(self,host='127.0.0.1',port=7331):
        self._addr=(host,port)
        self._sock=None
        self._seq=0
        self._parser=LtcpStreamParser()
        self._frames=deque()

    def __enter__(self):
        self._sock=socket.create_connection(self._addr,timeout=5)
        return self

    def __exit__(self,*exc):
        if self._sock is not None:self._sock.close()
        return False

    def _next_seq(self):
        self._seq=(self._seq+1)&0xffff
        return self._seq

    def _receive(self,deadline):
        while True:
            if self._frames:return self._frames.popleft()
            remaining=deadline-time.monotonic()
            if remaining<=0:raise TimeoutError('no LTCP response; restart local QEMU if needed')
            self._sock.settimeout(remaining)
            chunk=self._sock.recv(4096)
            if not chunk:raise ConnectionError('peer closed the connection; reconnect')
            for byte in chunk:
                frame=self._parser.feed(byte)
                if frame is not None:self._frames.append(frame)

    def request(self,command_id,sequence=None,payload=b'',seconds=5):
        sequence=self._next_seq() if sequence is None else sequence
        self._sock.sendall(LtcpCodec.build(LtcpFrame(1,sequence,command_id,payload)))
        deadline=time.monotonic()+seconds
        while True:
            frame=self._receive(deadline)
            if (frame.frame_type,frame.sequence,frame.command_id)==(2,sequence,command_id):
                return [frame]


class BridgeTransport(TcpTransport):
    """Same LTCP commands carried as hex lines by the organizer's bridge."""
    def __init__(self,host,port):
        super().__init__(host,port)
        self._buf=b''
        self.flag_line=None

    def __enter__(self):
        super().__enter__()
        try:
            deadline=time.monotonic()+10
            while True:
                line=self._line(deadline)
                self._control(line)
                if line.startswith('#') and 'BRIDGE' in line:break
            reply=self.request(1,seconds=15)[0]
            if reply.payload!=b'\0PONG':raise BridgeTransportError('instance is not ready')
            return self
        except BaseException:
            self.__exit__()
            raise

    def _line(self,deadline):
        while b'\n' not in self._buf:
            if len(self._buf)>2048:raise BridgeTransportError('oversized bridge response')
            remaining=deadline-time.monotonic()
            if remaining<=0:raise TimeoutError('bridge response timed out; reconnect')
            self._sock.settimeout(remaining)
            chunk=self._sock.recv(4096)
            if not chunk:raise ConnectionError('instance closed; reconnect for a fresh session')
            self._buf+=chunk
        raw,self._buf=self._buf.split(b'\n',1)
        if len(raw)>2048:raise BridgeTransportError('oversized bridge response')
        return raw.decode('ascii').strip()

    def _control(self,line):
        if line.startswith(('# BUSY','# TIMEOUT','# ERR')):
            raise BridgeTransportError(line[2:])
        if line.startswith('FLAG '):self.flag_line=line

    def request(self,command_id,sequence=None,payload=b'',seconds=5):
        sequence=self._next_seq() if sequence is None else sequence
        packet=LtcpCodec.build(LtcpFrame(1,sequence,command_id,payload))
        self._sock.sendall(packet.hex().encode('ascii')+b'\n')
        deadline=time.monotonic()+seconds
        reply=None
        while True:
            line=self._line(deadline)
            self._control(line)
            if line and not line.startswith(('#','FLAG ')):
                try:frame=LtcpCodec.parse(bytes.fromhex(line))
                except (ValueError,LtcpError):continue
                if (frame.frame_type,frame.sequence,frame.command_id)==(2,sequence,command_id):
                    reply=frame
            if reply is not None:
                # The success notification can arrive in the next TCP fragment.
                if command_id!=11 or reply.payload[:1]!=b'\0' or self.flag_line:
                    return [reply]


# ======================================================================
# Stacja naziemna — interfejs uzytkownika
# ======================================================================

CMD_PING = 0x00000001
CMD_GET_INFO = 0x00000002
CMD_GET_TELEMETRY = 0x00000003
CMD_SESSION_OPEN = 0x00000004
CMD_SESSION_STATUS = 0x00000005
CMD_SESSION_CLOSE = 0x00000006
CMD_AUTH_BEGIN = 0x00000007
CMD_AUTH_CONFIRM = 0x00000008
CMD_SESSION_SUSPEND = 0x00000009
CMD_SESSION_RESUME = 0x0000000A
CMD_ARCHIVE_EXPORT = 0x0000000B

STATUS_NAMES = {
    0x00: "OK",
    0x01: "ERR_UNKNOWN",
    0x02: "ERR_BAD_LENGTH",
    0x03: "ERR_BAD_STATE",
    0x04: "ERR_INTERNAL",
    0x05: "ERR_FORBIDDEN",
}
STATE_NAMES = {0x00: "NONE", 0x01: "ACTIVE", 0x02: "SUSPENDED"}
ROLE_NAMES = {0x00: "NONE", 0x01: "OPERATOR", 0x02: "SERVICE"}
AUTH_NAMES = {0x00: "NONE", 0x01: "IN_PROGRESS"}

HELP_TEXT = """Commands:
  ping
  info
  telemetry
  status
  open
  close
  auth-begin <service>
  auth-confirm [token-hex]
  suspend
  resume [session-id]
  export
  raw <command-id> [payload-hex]
  help
  quit"""

LOCAL_NOTE = ("UWAGA: lokalna instancja to trening — flage wydaje wylacznie "
              "instancja organizatora (groundstation.py --remote)")


class GroundstationShell(object):
    """Interfejs uzytkownika stacji naziemnej AERO-RELAY-02."""

    NAME = "AERO Groundstation 2.0"
    DEVICE = "AERO-RELAY-02"

    def __init__(self, transport, remote_addr=None, out=None):
        self._tr = transport
        self._remote = remote_addr
        self._out = out if out is not None else sys.stdout
        self.last_session_id = None
        self._printed_flag = None

    def say(self, text=""):
        print(text, file=self._out)

    def _status_name(self, code):
        return STATUS_NAMES.get(code, "ERR_0x%02x" % code)

    @staticmethod
    def _render_bytes(data):
        """Tekst gdy w przewazajacej czesci drukowalny, w przeciwnym razie hex."""
        if not data:
            return ""
        printable = sum(1 for b in data if 0x20 <= b < 0x7f)
        if printable * 10 >= len(data) * 7:
            return "".join(
                chr(b) if 0x20 <= b < 0x7f else ("\\x%02x" % b)
                for b in data)
        return data.hex()

    def _maybe_flag(self):
        flag_line = getattr(self._tr, "flag_line", None)
        if flag_line and flag_line != self._printed_flag:
            self.say("*** %s ***" % flag_line)
            self._printed_flag = flag_line

    def _show_response(self, frame):
        payload = frame.payload
        if not payload:
            self.say("(pusta odpowiedz)")
            return
        status = payload[0]
        rest = payload[1:]
        if rest:
            self.say("[%s] %s" % (self._status_name(status),
                                  self._render_bytes(rest)))
        else:
            self.say("[%s]" % self._status_name(status))

    def _cmd_simple(self, command_id, seconds=5):
        frames = self._tr.request(command_id, seconds=seconds)
        if not frames:
            self.say("(brak odpowiedzi)")
            return
        for fr in frames:
            self._show_response(fr)

    def _cmd_telemetry(self):
        for fr in self._tr.request(CMD_GET_TELEMETRY, seconds=5):
            p = fr.payload
            if p and p[0] == LTCP_OK and len(p) >= 17:
                vals = [int.from_bytes(p[i:i + 4], "little")
                        for i in (1, 5, 9, 13)]
                self.say("rx_frames=%d tx_frames=%d rx_errors=%d "
                         "sessions_opened=%d" % tuple(vals))
            else:
                self._show_response(fr)

    def _cmd_status(self):
        for fr in self._tr.request(CMD_SESSION_STATUS, seconds=5):
            p = fr.payload
            if p and p[0] == LTCP_OK and len(p) >= 9:
                state = p[1]
                sid = int.from_bytes(p[2:6], "little")
                req, granted, auth = p[6], p[7], p[8]
                self.say("state=%s session_id=%d role_requested=%s "
                         "role_granted=%s auth=%s"
                         % (STATE_NAMES.get(state, "0x%02x" % state), sid,
                            ROLE_NAMES.get(req, "0x%02x" % req),
                            ROLE_NAMES.get(granted, "0x%02x" % granted),
                            AUTH_NAMES.get(auth, "0x%02x" % auth)))
            else:
                self._show_response(fr)

    def _cmd_open(self):
        for fr in self._tr.request(CMD_SESSION_OPEN, seconds=5):
            p = fr.payload
            if p and p[0] == LTCP_OK and len(p) >= 6:
                sid = int.from_bytes(p[1:5], "little")
                self.last_session_id = sid
                self.say("session_id=%d role_granted=%s"
                         % (sid, ROLE_NAMES.get(p[5], "0x%02x" % p[5])))
            else:
                self._show_response(fr)

    def _cmd_auth_begin(self, args):
        role_name = args[0].lower() if args else "service"
        role = {"operator": 0x01, "service": 0x02}.get(role_name)
        if role is None:
            self.say("ERROR: unknown role: %r (available: service)" % role_name)
            return
        frames = self._tr.request(CMD_AUTH_BEGIN, payload=bytes((role,)),
                                  seconds=5)
        if not frames:
            self.say("(brak odpowiedzi)")
            return
        p = frames[0].payload
        if p and p[0] == LTCP_OK and len(p) >= 3:
            self.say("role_requested=%s auth=%s"
                     % (ROLE_NAMES.get(p[1], "0x%02x" % p[1]),
                        AUTH_NAMES.get(p[2], "0x%02x" % p[2])))
        else:
            self._show_response(frames[0])

    def _cmd_auth_confirm(self, args):
        payload = b""
        if args:
            try:
                payload = bytes.fromhex(args[0])
            except ValueError:
                self.say("ERROR: invalid token-hex: %r" % args[0])
                return
            if len(payload) > 32:
                self.say("ERROR: token longer than 32 bytes")
                return
        frames = self._tr.request(CMD_AUTH_CONFIRM, payload=payload,
                                  seconds=5)
        if not frames:
            self.say("(brak odpowiedzi)")
            return
        self._show_response(frames[0])

    def _cmd_resume(self, args):
        sid = self.last_session_id
        if args:
            try:
                sid = int(args[0], 0)
            except ValueError:
                self.say("ERROR: invalid session-id: %r" % args[0])
                return
        if sid is None:
            self.say("ERROR: session-id unknown (open a session first "
                     "or pass it explicitly)")
            return
        if not 0 <= sid <= 0xffffffff:
            self.say("ERROR: session-id outside uint32 range")
            return
        payload = int(sid).to_bytes(4, "little")
        frames = self._tr.request(CMD_SESSION_RESUME, payload=payload,
                                  seconds=5)
        if not frames:
            self.say("(brak odpowiedzi)")
            return
        p = frames[0].payload
        if p and p[0] == LTCP_OK and len(p) >= 5:
            self.last_session_id = sid
            self.say("state=%s role_requested=%s role_granted=%s auth=%s"
                     % (STATE_NAMES.get(p[1], "0x%02x" % p[1]),
                        ROLE_NAMES.get(p[2], "0x%02x" % p[2]),
                        ROLE_NAMES.get(p[3], "0x%02x" % p[3]),
                        AUTH_NAMES.get(p[4], "0x%02x" % p[4])))
        else:
            self._show_response(frames[0])

    def _cmd_export(self):
        frames = self._tr.request(CMD_ARCHIVE_EXPORT, seconds=5)
        if not frames:
            self.say("(brak odpowiedzi)")
            return
        p = frames[0].payload
        if p and p[0] == LTCP_OK and len(p) >= 3:
            n = int.from_bytes(p[1:3], "little")
            blob = p[3:3 + n]
            self.say("[OK] archive (%d B):" % n)
            self.say(blob.rstrip(b"\0").decode("ascii", errors="replace").replace("\r\n", "\n"))
            self._maybe_flag()
            if self._remote is None:
                self.say(LOCAL_NOTE)
        else:
            self._show_response(frames[0])

    def _cmd_raw(self, args):
        if not args:
            self.say("ERROR: usage: raw <command-id> [payload-hex]")
            return
        try:
            command_id = int(args[0], 0)
        except ValueError:
            self.say("ERROR: invalid command id: %r" % args[0])
            return
        if not 0 <= command_id <= 0xFFFFFFFF:
            self.say("ERROR: command id outside 32-bit range")
            return
        payload = b""
        if len(args) > 1:
            try:
                payload = bytes.fromhex(args[1])
            except ValueError:
                self.say("ERROR: invalid payload-hex: %r" % args[1])
                return
            if len(payload) > LTCP_MAX_PAYLOAD:
                self.say("ERROR: payload longer than %d bytes"
                         % LTCP_MAX_PAYLOAD)
                return
        frames = self._tr.request(command_id, payload=payload, seconds=5)
        if not frames:
            self.say("(brak odpowiedzi)")
            return
        for fr in frames:
            self._show_response(fr)
        self._maybe_flag()

    def run_line(self, line):
        """Wykonuje jedna linie; zwraca False gdy nalezy zakonczyc."""
        line = line.strip()
        if not line:
            return True
        parts = line.split()
        cmd = parts[0].lower()
        args = parts[1:]
        if cmd in ("quit", "exit"):
            return False
        if cmd == "help":
            self.say(HELP_TEXT)
        elif cmd == "ping":
            self._cmd_simple(CMD_PING)
        elif cmd == "info":
            self._cmd_simple(CMD_GET_INFO)
        elif cmd == "telemetry":
            self._cmd_telemetry()
        elif cmd == "status":
            self._cmd_status()
        elif cmd == "open":
            self._cmd_open()
        elif cmd == "close":
            self._cmd_simple(CMD_SESSION_CLOSE)
        elif cmd == "auth-begin":
            self._cmd_auth_begin(args)
        elif cmd == "auth-confirm":
            self._cmd_auth_confirm(args)
        elif cmd == "suspend":
            self._cmd_simple(CMD_SESSION_SUSPEND)
        elif cmd == "resume":
            self._cmd_resume(args)
        elif cmd == "export":
            self._cmd_export()
        elif cmd == "raw":
            self._cmd_raw(args)
        else:
            self.say("ERROR: unknown command: %s (type help)" % parts[0])
        return True

    def run(self):
        """Petla interaktywna."""
        self.say(self.NAME)
        if self._remote is None:
            self.say("Device: %s (local)" % self.DEVICE)
        else:
            self.say("Device: %s (remote %s:%d)"
                     % (self.DEVICE, self._remote[0], self._remote[1]))
        self.say()
        try:
            while True:
                line = input("aero> ")
                if not self.run_line(line):
                    break
        except EOFError:
            pass


def parse_remote(remote):
    host,sep,port=remote.rpartition(':')
    if (not sep or not host or any(c.isspace() for c in host)
            or not port.isdigit() or not 1<=int(port)<=65535):
        raise ValueError('remote address must be HOST:PORT (port 1..65535)')
    return host,int(port)


def main(argv=None):
    parser=argparse.ArgumentParser(description='AERO Groundstation 2.0 — TCP client')
    parser.add_argument('--port',type=int,default=7331,help='local QEMU TCP port (7331)')
    parser.add_argument('--remote',metavar='HOST:PORT',
                        help='connect to the organizer bridge at HOST:PORT')
    parser.add_argument('--eval',dest='eval_cmds',help='commands separated by semicolons')
    args=parser.parse_args(argv)
    if not 1<=args.port<=65535:parser.error('port must be between 1 and 65535')
    remote=None
    if args.remote is not None:
        try:remote=parse_remote(args.remote)
        except ValueError as exc:parser.error(str(exc))
    endpoint=BridgeTransport(*remote) if remote else TcpTransport(port=args.port)
    try:
        with endpoint as transport:
            shell=GroundstationShell(transport,remote_addr=remote)
            if args.eval_cmds is None:shell.run()
            else:
                for line in args.eval_cmds.split(';'):
                    if not shell.run_line(line):break
    except (OSError,BridgeTransportError) as exc:
        print('ERROR: %s'%exc,file=sys.stderr)
        print('Local: start ./run.sh in another terminal with the same --port. '
              'Remote: use --remote HOST:PORT from the organizer.',file=sys.stderr)
        return 1
    except KeyboardInterrupt:return 0
    return 0


if __name__=='__main__':sys.exit(main())
