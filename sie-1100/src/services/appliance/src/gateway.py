#!/usr/bin/env python3
"""
HTTP gateway for the SIE-1100 serial-to-Ethernet converter.

Serves the technician web interface and a small JSON API. Talks to the
management worker over a Unix socket. Runs as the unprivileged web
account; technician pages are behind HTTP basic authentication.
"""
import base64
import binascii
import json
import os
import signal
import socket
import socketserver
import sys
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

MGMT_SOCKET = os.environ.get("MGMT_SOCKET", "/run/appliance/management.sock")

# Technician credentials. The device ships with a documented default
# technician login, the same way the printed quick-start card lists it;
# customers are expected to change it during commissioning.
TECH_USERNAME = "technician"
TECH_PASSWORD = "sie-1100"
AUTH_REALM = "SIE-1100"

STATIC_DIR = os.environ.get("APPLIANCE_STATIC",
                             os.path.join(os.path.dirname(
                                 os.path.abspath(__file__)), "static"))
CAPTURE_PATH = os.path.join(os.environ.get("CAPTURE_DIR", "/tmp"),
                            "capture.pcap")

# The console is plain static files served from disk. Nothing is built,
# nothing is fetched from a CDN, and the appliance works with no network
# beyond its own management port.
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/static/app.css": ("app.css", "text/css; charset=utf-8"),
    "/static/app.js": ("app.js", "application/javascript; charset=utf-8"),
}


def log(msg):
    sys.stderr.write("[gateway] %s\n" % msg)
    sys.stderr.flush()


# The longest the management worker can hold a request open is the
# packet-capture diagnostic, which runs the sniffer for as long as the
# requested timeout (up to CAPTURE_MAX_SECONDS). The gateway has to wait
# longer than that, or it gives up first and turns a perfectly good
# capture into a "backend failure".
#
# The worker enforces the capture limit itself, so the gateway only needs
# to stay out of the way; the margin covers the round trip and the
# worker writing the pcap out afterwards.
CAPTURE_MAX_SECONDS = 30
MGMT_TIMEOUT = CAPTURE_MAX_SECONDS + 20

# The shortest capture the diagnostic accepts. A caller that only needs
# the diagnostic to fire can ask for a one-second run; the default is
# still the worker's normal capture duration.
CAPTURE_MIN_SECONDS = 1


def mgmt_request(path, payload=None):
    """Forward one request to the management worker."""
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(MGMT_TIMEOUT)
    sock.connect(MGMT_SOCKET)
    if payload is None:
        sock.sendall((path + "\n").encode())
    else:
        sock.sendall((path + " " + json.dumps(payload) + "\n").encode())
    reply = b""
    while b"\n" not in reply:
        chunk = sock.recv(65536)
        if not chunk:
            break
        reply += chunk
    sock.close()
    return json.loads(reply.decode(errors="replace"))


class Handler(BaseHTTPRequestHandler):
    server_version = "SIE-1100/1.4.2"

    def log_message(self, fmt, *args):
        log("%s - %s" % (self.client_address[0], fmt % args))

    def _authorized(self):
        header = self.headers.get("Authorization", "")
        if not header.startswith("Basic "):
            return False
        try:
            decoded = base64.b64decode(header[6:]).decode()
        except (binascii.Error, UnicodeDecodeError):
            return False
        user, _, password = decoded.partition(":")
        return user == TECH_USERNAME and password == TECH_PASSWORD

    def _send_json(self, obj, code=200):
        body = (json.dumps(obj) + "\n").encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, html):
        body = html.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_static(self, name, ctype):
        """Serve one console asset from the appliance's own filesystem."""
        path = os.path.join(STATIC_DIR, name)
        try:
            with open(path, "rb") as fh:
                body = fh.read()
        except OSError as exc:
            log("WARN", "cannot read %s: %s" % (path, exc))
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def _send_pcap(self):
        """Send the latest capture as a downloadable pcap file."""
        with open(CAPTURE_PATH, "rb") as fh:
            size = os.fstat(fh.fileno()).st_size
            self.send_response(200)
            self.send_header("Content-Type", "application/vnd.tcpdump.pcap")
            self.send_header("Content-Disposition",
                             'attachment; filename="sie-1100-capture.pcap"')
            self.send_header("Content-Length", str(size))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            while True:
                chunk = fh.read(65536)
                if not chunk:
                    break
                self.wfile.write(chunk)

    def _send_capture(self, args):
        reply = mgmt_request("/diagnostics/capture", args)
        if reply.get("error"):
            self._send_json(reply)
            return
        self._send_pcap()

    def _require_auth(self):
        if self._authorized():
            return True
        body = (b"Authentication required. Default technician login is "
                b"documented in the appliance quick-start card.")
        self.send_response(401)
        self.send_header("WWW-Authenticate",
                         'Basic realm="%s"' % AUTH_REALM)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        return False

    def _capture_args(self, query):
        """Collect the packet capture parameters from the query string.

        The numeric ones are passed through as integers so the worker
        can range check them; a value that is not a number is dropped
        and the worker's default applies.

        The capture duration is only passed on when the caller asked for
        one. The worker's own default is the normal capture duration; a
        caller that wants a quick one says so.
        """
        args = {"iface": query.get("iface", [""])[0]}

        filt = query.get("filter")
        if filt:
            args["filter"] = filt[0]

        for key in ("count", "snaplen", "timeout"):
            values = query.get(key)
            if not values:
                continue
            try:
                args[key] = int(values[0])
            except ValueError:
                continue
        return args

    def do_GET(self):
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)

        # The console assets are public; the API behind them is not.
        if path in STATIC_FILES:
            name, ctype = STATIC_FILES[path]
            self._send_static(name, ctype)
            return

        if not path.startswith("/api/"):
            self.send_error(404)
            return
        if not self._require_auth():
            return

        try:
            if path == "/api/status":
                self._send_json(mgmt_request("/status"))
            elif path == "/api/config":
                self._send_json(mgmt_request("/config"))
            elif path == "/api/logs":
                self._send_json(mgmt_request("/logs"))
            elif path == "/api/diagnostics/capture":
                self._send_capture(self._capture_args(query))
            elif path == "/api/diagnostics/bundle":
                reply = mgmt_request("/diagnostics/bundle")
                blob = base64.b64decode(reply.get("bundle", ""))
                self.send_response(200)
                self.send_header("Content-Type", "application/gzip")
                self.send_header("Content-Disposition",
                                 "attachment; filename=sie-1100-support.tgz")
                self.send_header("Content-Length", str(len(blob)))
                self.end_headers()
                self.wfile.write(blob)
            else:
                self.send_error(404)
        except (OSError, ValueError) as exc:
            self._send_json({"error": "backend failure: %s" % exc}, 502)

    def do_POST(self):
        parsed = urllib.parse.urlsplit(self.path)
        if not parsed.path.startswith("/api/"):
            self.send_error(404)
            return
        if not self._require_auth():
            return

        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length else b""
        try:
            payload = json.loads(raw.decode()) if raw else None
        except ValueError:
            payload = None

        try:
            if parsed.path == "/api/config":
                self._send_json(mgmt_request("/config", payload))
            elif parsed.path == "/api/config/revert":
                self._send_json(mgmt_request("/config/revert"))
            elif parsed.path == "/api/diagnostics/capture":
                query = urllib.parse.parse_qs(parsed.query)
                args = self._capture_args(query)
                if payload:
                    args.update(payload)
                self._send_capture(args)
            else:
                self.send_error(404)
        except (OSError, ValueError) as exc:
            self._send_json({"error": "backend failure: %s" % exc}, 502)


class Server(socketserver.ThreadingMixIn, HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main():
    # The gateway is started as a background job by the init script. When
    # that script exits, the shell sends SIGHUP to its jobs, and the
    # default action is to terminate. A daemon must outlive its starter.
    signal.signal(signal.SIGHUP, signal.SIG_IGN)

    # Give the management worker a moment to come up first.
    for _ in range(50):
        if os.path.exists(MGMT_SOCKET):
            break
        time.sleep(0.1)
    srv = Server(("0.0.0.0", 8080), Handler)
    log("listening on 0.0.0.0:8080")
    srv.serve_forever()


if __name__ == "__main__":
    main()
