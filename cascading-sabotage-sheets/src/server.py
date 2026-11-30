#!/usr/bin/env python3
"""Build one per-instance ROM at boot, then serve only its public page."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import secrets
import tempfile
from urllib.parse import unquote, urlsplit

from build import build


class Handler(BaseHTTPRequestHandler):
    page = b""

    def do_GET(self):
        self.serve(head=False)

    def do_HEAD(self):
        self.serve(head=True)

    def serve(self, head):
        path = unquote(urlsplit(self.path).path)
        if path not in ("/", "/index.html"):
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(self.page)))
        self.end_headers()
        if not head:
            self.wfile.write(self.page)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def log_message(self, format_string, *args):
        # Paths may be player-controlled. No keys or flags are logged.
        pass


def main():
    # Static flag baked into the image; every instance still gets a fresh code.
    flag = (Path(__file__).resolve().parent / "flag.txt").read_text().strip()
    config = {"service_code": os.environ.pop("SERVICE_CODE", None) or secrets.token_hex(8).upper(),
              "seed": secrets.randbits(64), "flag": flag}
    with tempfile.TemporaryDirectory(prefix="skeld-instance-") as temporary:
        output = Path(temporary)
        build(config, output)
        Handler.page = (output / "dist/electrical-panel.html").read_bytes()
    # The page is in memory; nothing on disk is needed after boot.
    address = ("0.0.0.0", int(os.environ.get("PORT", "8080")))
    print(f"Electrical panel ready on port {address[1]}", flush=True)
    ThreadingHTTPServer(address, Handler).serve_forever()


if __name__ == "__main__":
    main()
