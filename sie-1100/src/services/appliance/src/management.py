#!/usr/bin/env python3
"""
Management worker for the SIE-1100 serial-to-Ethernet converter.

Owns the appliance's configuration file and the technician diagnostics.
Runs as the unprivileged management account. It talks to the gateway over
a Unix socket, to the serial daemon over a second one, and to the link
controller that attaches the serial port to the OT-side device.
"""
import base64
import io
import json
import os
import signal
import socket
import struct
import subprocess
import sys
import tarfile
import threading
import time
import zlib

MGMT_SOCKET = os.environ.get("MGMT_SOCKET", "/run/appliance/management.sock")
# The shared appliance group. The web account and the management account
# are both members of it; it is what gates the management socket.
APPLIANCE_GID = int(os.environ.get("APPLIANCE_GID", "1002"))
CONFIG_PATH = os.environ.get("SERIALD_CONFIG", "/data/seriald/port.cfg")
SERIALD_SOCKET = os.environ.get("SERIALD_SOCKET", "/run/seriald/control.sock")
IDENTITY_PATH = os.environ.get("APPLIANCE_IDENTITY", "/etc/appliance/identity")
CAPTURE_DIR = os.environ.get("CAPTURE_DIR", "/tmp")
CAPTURE_PATH = os.path.join(CAPTURE_DIR, "capture.pcap")

# The link controller runs on the lab host, next to the emulator. The
# guest reaches it at QEMU's user-mode host address, which is the
# machine running QEMU: the lab host for a local launcher, and the
# container when the appliance runs under Docker. Either way it is where
# the controller listens.
DEVLINK_ADDR = ("10.0.2.2", 4712)

# Device identity. Real units read this from a one-time-programmed EEPROM;
# the appliance image ships it as a file (see IDENTITY_PATH). The keys are
# the field names in that file, upper case; the values are the strings the
# web interface shows.
IDENTITY_FIELDS = ("MODEL", "SERIAL", "FIRMWARE")

# Fallback used only when the identity file is missing or unreadable.
IDENTITY_FALLBACK = {
    "MODEL": "SIE-1100",
    "SERIAL": "SIE-1100-000000",
    "FIRMWARE": "1.4.2",
}

IDENTITY = dict(IDENTITY_FALLBACK)

# Factory defaults. The on-disk configuration is the authoritative state;
# this is what "revert" restores.
#
# The port comes up enabled: a converter that ships with its serial port
# detached would not pass its own commissioning test.
DEFAULTS = {
    "baud": 115200,
    "data_bits": 8,
    "parity": 0,
    "stop_bits": 1,
    "port_enabled": 1,
    "buf_rx": 512,
    "buf_tx": 512,
}

# Ranges the web form accepts. The management console only ever writes
# values that pass this check; the file on disk is written by this worker.
#
# The transmit buffer is capped at the size of the daemon's staging area,
# so a value written through this form can never overrun it. The console
# is for the parameters a technician actually changes.
LIMITS = {
    "baud": (9600, 230400),
    "data_bits": (5, 8),
    "parity": (0, 2),
    "stop_bits": (1, 2),
    "port_enabled": (0, 1),
    "buf_rx": (64, 512),
    "buf_tx": (64, 512),
}

BAUDS = (9600, 19200, 38400, 57600, 115200, 230400)

# Packet capture limits. The diagnostic is meant to be small and bounded;
# these keep a single request from holding the worker for long.
CAPTURE_LIMITS = {
    "count": 2000,
    "snaplen": 262144,
    "timeout": 30,
}

# The capture diagnostic is meant to be quick: a technician clicks the
# button and gets a pcap back. The shortest run the sniffer can do is
# one second, and a caller that only wants the diagnostic to fire can
# ask for it. The default stays the normal capture duration, so the
# console behaves the way a technician expects.
CAPTURE_MIN_SECONDS = 1
CAPTURE_DEFAULT_SECONDS = CAPTURE_LIMITS["timeout"]

# The capture filters the console offers. These are named presets, not a
# free-form expression: the filter is chosen from a fixed list and the
# name is mapped to a filter string here. The interface name is the only
# free-form field in the diagnostic.
CAPTURE_FILTERS = {
    "all": "",
    "tcp": "tcp",
    "udp": "udp",
    "icmp": "icmp",
}

CAPTURE_DEFAULT_FILTER = "all"

CFG_MAGIC = b"SRL1"
CFG_VERSION = 1

CONFIG = dict(DEFAULTS)
STARTED_AT = time.time()

# Recent log lines, served through the gateway's log view.
LOG_RING = []
LOG_RING_MAX = 32

# The timestamp prefix every log line carries: "YYYY-MM-DD HH:MM:SS".
LOG_STAMP_LEN = len("2024-01-01 00:00:00")


def log(level, msg):
    stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
    line = "%s [%s] %s" % (stamp, level, msg)
    sys.stderr.write("[management] %s\n" % line)
    sys.stderr.flush()
    LOG_RING.append(line)
    del LOG_RING[:-LOG_RING_MAX]


def log_sort_key(line):
    """Sort key for a log line, so lines from different sources can be
    merged into one chronological stream.

    The leading timestamp is "YYYY-MM-DD HH:MM:SS", which sorts
    lexicographically in chronological order. Lines without a parsable
    timestamp sort last, keeping them visible instead of losing them.
    """
    stamp = line[:LOG_STAMP_LEN]
    try:
        time.strptime(stamp, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return (1, line)
    return (0, stamp, line)


# ---------------------------------------------------------------------------
# Configuration file
# ---------------------------------------------------------------------------
#
# The file is the vendor's binary configuration image, the same record the
# daemon reads: a small header (magic, version, payload length, CRC32 over
# the payload) followed by the settings struct, little-endian:
#
#     int32  baud
#     u8     data_bits, parity, stop_bits, port_enabled
#     int32  buf_rx, buf_tx
#
# This worker validates form input before it writes the file. The daemon
# validates the header when it reads the file back.

CFG_STRUCT = struct.Struct("<iBBBBii")
CFG_HEADER = struct.Struct("<4sIII")


def encode_config(cfg):
    payload = CFG_STRUCT.pack(cfg["baud"], cfg["data_bits"], cfg["parity"],
                              cfg["stop_bits"], cfg["port_enabled"],
                              cfg["buf_rx"], cfg["buf_tx"])
    header = CFG_HEADER.pack(CFG_MAGIC, CFG_VERSION, len(payload),
                             zlib_crc32(payload))
    return header + payload


def decode_config(blob):
    magic, _version, _length, _crc = CFG_HEADER.unpack_from(blob, 0)
    if magic != CFG_MAGIC:
        raise ValueError("not a configuration image")
    payload = blob[CFG_HEADER.size:CFG_HEADER.size + CFG_STRUCT.size]
    baud, data_bits, parity, stop_bits, port_enabled, buf_rx, buf_tx = \
        CFG_STRUCT.unpack(payload)
    return {
        "baud": baud,
        "data_bits": data_bits,
        "parity": parity,
        "stop_bits": stop_bits,
        "port_enabled": port_enabled,
        "buf_rx": buf_rx,
        "buf_tx": buf_tx,
    }


def zlib_crc32(data):
    return zlib.crc32(data) & 0xFFFFFFFF


def read_config_from_disk():
    """Load the authoritative configuration. Falls back to defaults."""
    global CONFIG
    try:
        with open(CONFIG_PATH, "rb") as fh:
            CONFIG = decode_config(fh.read())
        log("INFO", "loaded configuration from %s" % CONFIG_PATH)
    except (OSError, ValueError, struct.error) as exc:
        log("WARN", "no usable configuration on disk (%s), writing defaults" % exc)
        CONFIG = dict(DEFAULTS)
        write_config(CONFIG)


def write_config(cfg):
    """Write the daemon's configuration file (atomically)."""
    os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "wb") as fh:
        fh.write(encode_config(cfg))
    os.replace(tmp, CONFIG_PATH)


def validate(payload):
    """Check a configuration payload from the web form. Returns (ok, message)."""
    for key, (lo, hi) in LIMITS.items():
        if key not in payload:
            continue
        val = payload[key]
        if not isinstance(val, int):
            return False, "%s must be a number" % key
        if key == "baud":
            if val not in BAUDS:
                return False, "unsupported baud rate %d" % val
        elif not (lo <= val <= hi):
            return False, "%s out of range (%d..%d)" % (key, lo, hi)
    return True, "ok"


# ---------------------------------------------------------------------------
# Serial daemon control socket
# ---------------------------------------------------------------------------

def seriald_request(escape):
    """Send one control escape and read the daemon's reply."""
    try:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(5)
        sock.connect(SERIALD_SOCKET)
        sock.sendall(escape)
        reply = b""
        while b"\n" not in reply:
            chunk = sock.recv(8192)
            if not chunk:
                break
            reply += chunk
        sock.close()
        return json.loads(reply.decode(errors="replace"))
    except (OSError, ValueError) as exc:
        log("WARN", "seriald request failed: %s" % exc)
        return None


def ask_seriald_reload():
    """Ask the daemon to re-read its configuration file."""
    try:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(5)
        sock.connect(SERIALD_SOCKET)
        sock.sendall(b"\x01r")
        sock.close()
        return True
    except OSError as exc:
        log("WARN", "reload request failed: %s" % exc)
        return False


def seriald_status():
    return seriald_request(b"\x01s")


def seriald_logs():
    reply = seriald_request(b"\x01l")
    if reply is None:
        return []
    return reply.get("logs", [])


# Lines that only record a technician poking at the service. They are
# noise in the log view: the view is refreshed by the console itself,
# so every poll would otherwise add a "logs requested" line, and the
# view would grow with the act of looking at it.
REQUEST_NOISE = (
    "logs requested by uid=",
    "status requested by uid=",
    "client connected uid=",
    "client disconnected",
)


def is_request_noise(line):
    """True for a log line that only records a management request."""
    return any(marker in line for marker in REQUEST_NOISE)


def merged_logs():
    """The service log as one chronological stream.

    The daemon and the worker keep separate rings. Serving them one
    after the other would show two blocks whose timestamps interleave,
    so the two are merged by timestamp instead.
    """
    lines = [ln for ln in seriald_logs() + list(LOG_RING)
             if not is_request_noise(ln)]
    lines.sort(key=log_sort_key)
    return lines


# ---------------------------------------------------------------------------
# Link controller (the system-side half of the serial link)
# ---------------------------------------------------------------------------

LINK_STATE = {"link": "down"}


def notify_devlink():
    """Tell the link controller whether the port is enabled.

    The port itself is moved by the appliance platform, not by the daemon;
    this worker only reports what the configuration asks for. Failure is
    not fatal: the serial daemon and the web UI keep working.
    """
    want = "attach" if CONFIG["port_enabled"] else "detach"
    try:
        sock = socket.create_connection(DEVLINK_ADDR, timeout=3)
        sock.sendall((want + "\n").encode())
        ack = sock.recv(64).decode(errors="replace").strip()
        sock.close()
        LINK_STATE["link"] = "up" if "up" in ack else "down"
        log("INFO", "serial link %s" % LINK_STATE["link"])
        return True
    except OSError as exc:
        log("WARN", "link controller not reachable (%s)" % exc)
        return False


# ---------------------------------------------------------------------------
# Packet capture diagnostic
# ---------------------------------------------------------------------------

def start_capture(iface, filt=None, count=None, snaplen=None, timeout=None):
    """
    Start a packet capture on the given interface.

    The capture runs the system packet sniffer for a few seconds and
    stores the pcap where the web gateway can download it.
    """
    # Interface names on this product never contain whitespace or quotes:
    # names like "eth0", "eth1" or "lo", with VLAN suffixes when the
    # customer segments the OT network. The character check keeps those
    # honest; a name stays far below the buffer size.
    #
    # Note: this check is deliberately incomplete. It rejects whitespace
    # and quotes, but not the shell metacharacters, and the name is
    # interpolated into a "shell=True" command line below. That is the
    # flaw the challenge is built around: the technician console is the
    # way in, and the injected command runs as the management account.
    # See organizer/WRITEUP.md, "Stage 1 - command injection in the
    # management worker".
    if len(iface) > 128:
        return {"error": "interface name too long (max 128 characters)"}
    for ch in iface:
        if ch.isspace() or ch in "'\"":
            return {"error": "invalid characters in interface name"}

    # The remaining parameters come from the form and are range checked
    # here. The packet filter is a preset from a fixed list, so it
    # cannot break out of the command line.
    count = CAPTURE_LIMITS["count"] if count is None else count
    if not isinstance(count, int) or not (1 <= count <= CAPTURE_LIMITS["count"]):
        return {"error": "packet count out of range (1..%d)"
                % CAPTURE_LIMITS["count"]}

    snaplen = CAPTURE_LIMITS["snaplen"] if snaplen is None else snaplen
    if not isinstance(snaplen, int) or \
            not (64 <= snaplen <= CAPTURE_LIMITS["snaplen"]):
        return {"error": "snap length out of range (64..%d)"
                % CAPTURE_LIMITS["snaplen"]}

    timeout = (CAPTURE_DEFAULT_SECONDS if timeout is None else timeout)
    if not isinstance(timeout, int) or \
            not (CAPTURE_MIN_SECONDS <= timeout <= CAPTURE_LIMITS["timeout"]):
        return {"error": "timeout out of range (%d..%d seconds)"
                % (CAPTURE_MIN_SECONDS, CAPTURE_LIMITS["timeout"])}

    # The filter is chosen from a fixed list of presets. The name is
    # mapped to the filter expression here; nothing the caller sends is
    # used as an expression.
    if filt is None:
        filt = CAPTURE_DEFAULT_FILTER
    if filt not in CAPTURE_FILTERS:
        return {"error": "unknown capture filter (choose one of: %s)"
                % ", ".join(sorted(CAPTURE_FILTERS))}
    expression = CAPTURE_FILTERS[filt]

    try:
        os.unlink(CAPTURE_PATH)
    except FileNotFoundError:
        pass
    except OSError as exc:
        return {"error": "could not clear previous capture: %s" % exc}

    # The sniffer gets the wall-clock limit itself ("-G <seconds>" with
    # "-W 1" so it rotates exactly once), so it stops on its own and
    # closes the pcap cleanly. Killing it instead would truncate the
    # file and leave the download unreadable.
    #
    # The timeout is bounded above by CAPTURE_LIMITS, so it is a small
    # integer and cannot be anything but a number here.
    cmd = ("tcpdump -i %s -w %s -c %d -s %d -G %d -W 1 %s"
           % (iface, CAPTURE_PATH, count, snaplen, timeout,
              ("'%s'" % expression) if expression else ""))
    log("INFO", "starting capture: %s" % cmd)
    try:
        proc = subprocess.Popen(cmd, shell=True, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
    except OSError as exc:
        return {"error": "could not start capture: %s" % exc}

    stopped = "completed"
    try:
        # The sniffer's own limit is the timeout, so this waits a little
        # longer to let it finish and flush the file.
        proc.wait(timeout=timeout + 5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
        stopped = "stopped after timeout"

    if not os.path.exists(CAPTURE_PATH):
        return {"error": "capture produced no data", "detail": stopped}

    return {"interface": iface, "filter": filt, "count": count,
            "snaplen": snaplen, "result": stopped}


# ---------------------------------------------------------------------------
# Request handling
# ---------------------------------------------------------------------------

def handle(path, payload):
    """Handle one request from the gateway."""
    if path == "/status":
        sd = seriald_status() or {}
        return {
            "identity": {
                "model": IDENTITY["MODEL"],
                "serial": IDENTITY["SERIAL"],
                "firmware": IDENTITY["FIRMWARE"],
            },
            "uptime": int(time.time() - STARTED_AT),
            "port": "up" if CONFIG["port_enabled"] else "down",
            "link": LINK_STATE["link"],
            "rx_bytes": sd.get("rx_bytes", 0),
            "tx_bytes": sd.get("tx_bytes", 0),
            "config": CONFIG,
            "capture_filters": sorted(CAPTURE_FILTERS),
        }

    if path == "/config":
        if payload is None:
            return {"config": CONFIG}
        ok, message = validate(payload)
        if not ok:
            return {"error": message}
        CONFIG.update(payload)
        write_config(CONFIG)
        ask_seriald_reload()
        notify_devlink()
        return {"message": "configuration applied", "config": CONFIG}

    if path == "/config/revert":
        CONFIG.clear()
        CONFIG.update(DEFAULTS)
        write_config(CONFIG)
        ask_seriald_reload()
        notify_devlink()
        return {"message": "configuration reverted to defaults", "config": CONFIG}

    if path == "/diagnostics/capture":
        payload = payload or {}
        iface = payload.get("iface", "")
        if not iface:
            return {"error": "no interface given"}
        return start_capture(iface,
                             filt=payload.get("filter"),
                             count=payload.get("count"),
                             snaplen=payload.get("snaplen"),
                             timeout=payload.get("timeout"))

    if path == "/logs":
        return {"logs": merged_logs()}

    if path == "/diagnostics/bundle":
        return support_bundle()

    return {"error": "unknown request %s" % path}


def support_bundle():
    """Collect the service reports a technician would attach to a ticket."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for path, arcname in (
            ("/var/log/seriald.log", "logs/seriald.log"),
            ("/var/log/management.log", "logs/management.log"),
            (CONFIG_PATH, "config/port.cfg"),
        ):
            try:
                with open(path, "rb") as fh:
                    data = fh.read()
            except OSError:
                continue
            info = tarfile.TarInfo(arcname)
            info.size = len(data)
            info.mtime = int(time.time())
            tar.addfile(info, io.BytesIO(data))

        status = json.dumps(handle("/status", None), indent=2).encode()
        info = tarfile.TarInfo("status.json")
        info.size = len(status)
        info.mtime = int(time.time())
        tar.addfile(info, io.BytesIO(status))
    log("INFO", "support bundle collected")
    return {"bundle": base64.b64encode(buf.getvalue()).decode()}


def serve_client(conn):
    try:
        line = b""
        while b"\n" not in line:
            chunk = conn.recv(4096)
            if not chunk:
                break
            line += chunk
        if not line:
            return
        line = line.split(b"\n", 1)[0].decode(errors="replace")
        if " " in line:
            path, raw = line.split(" ", 1)
            try:
                payload = json.loads(raw)
            except ValueError:
                payload = None
        else:
            path, payload = line, None
        try:
            response = handle(path, payload)
        except Exception as exc:
            # A failing operation must not take the worker down or leave
            # the gateway waiting on a reply that never comes.
            log("ERR", "request %s failed: %s: %s"
                % (path, type(exc).__name__, exc))
            response = {"error": "%s: %s" % (type(exc).__name__, exc)}
        conn.sendall((json.dumps(response) + "\n").encode())
    except OSError as exc:
        log("WARN", "client error: %s" % exc)
    finally:
        conn.close()


def load_identity():
    """Read the device identity from the identity file."""
    global IDENTITY
    try:
        with open(IDENTITY_PATH) as fh:
            values = {}
            for ln in fh:
                ln = ln.strip()
                if not ln or ln.startswith("#") or "=" not in ln:
                    continue
                key, val = ln.split("=", 1)
                key = key.strip().upper()
                if key in IDENTITY_FIELDS:
                    values[key] = val.strip()
    except OSError as exc:
        log("WARN", "no identity file at %s (%s)" % (IDENTITY_PATH, exc))
        IDENTITY = dict(IDENTITY_FALLBACK)
        return

    if not values:
        log("WARN", "identity file at %s had no usable fields"
            % IDENTITY_PATH)
        IDENTITY = dict(IDENTITY_FALLBACK)
        return

    identity = dict(IDENTITY_FALLBACK)
    identity.update(values)
    IDENTITY = identity


def main():
    # The worker is started as a background job by the init script. When
    # that script exits, the shell sends SIGHUP to its jobs, and the
    # default action is to terminate. A daemon must outlive its starter.
    signal.signal(signal.SIGHUP, signal.SIG_IGN)

    load_identity()
    log("INFO", "management worker %s starting (model %s, serial %s)" %
        (IDENTITY["FIRMWARE"], IDENTITY["MODEL"], IDENTITY["SERIAL"]))
    read_config_from_disk()
    ask_seriald_reload()
    notify_devlink()

    try:
        os.unlink(MGMT_SOCKET)
    except OSError:
        pass
    os.makedirs(os.path.dirname(MGMT_SOCKET), exist_ok=True)

    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(MGMT_SOCKET)
    # The socket is owned by the shared appliance group, so the web
    # account can reach the worker without being able to do anything
    # else on the system. The worker is a member of that group, so it
    # can hand the socket over to it.
    try:
        os.chown(MGMT_SOCKET, -1, APPLIANCE_GID)
    except OSError as exc:
        log("WARN", "could not set the group on %s: %s" % (MGMT_SOCKET, exc))
    os.chmod(MGMT_SOCKET, 0o660)
    srv.listen(8)
    log("INFO", "listening on %s" % MGMT_SOCKET)

    while True:
        conn, _ = srv.accept()
        threading.Thread(target=serve_client, args=(conn,), daemon=True).start()


if __name__ == "__main__":
    main()
