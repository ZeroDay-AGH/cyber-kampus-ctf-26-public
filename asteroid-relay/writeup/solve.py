#!/usr/bin/env python3
"""Reference mainframe and optional end-to-end solver for Asteroid Relay."""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


def decode_segment(value: str) -> dict:
    return json.loads(base64.urlsafe_b64decode(value + "=" * (-len(value) % 4)))


def encode_segment(value: dict) -> str:
    raw = json.dumps(value, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def activate_token(token: str, serial: str) -> str:
    encoded_header, encoded_payload, _signature = token.split(".")
    header = decode_segment(encoded_header)
    payload = decode_segment(encoded_payload)
    payload["state"] = "on"
    payload["exp"] = int(time.time()) + 60
    signing_input = f"{encode_segment(header)}.{encode_segment(payload)}"
    key = f"unit:{serial.lower()}".encode()
    signature = hmac.new(key, signing_input.encode(), hashlib.sha256).digest()
    return f"{signing_input}.{base64.urlsafe_b64encode(signature).rstrip(b'=').decode()}"


class Mainframe(BaseHTTPRequestHandler):
    def read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        return json.loads(self.rfile.read(length))

    def reply(self, value: dict) -> None:
        body = json.dumps(value, separators=(",", ":")).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        request = self.read_json()
        path = urlsplit(self.path).path
        sequence = int(self.headers["X-ADS-Sequence"])
        print(f"{sequence} POST {path} {json.dumps(request, separators=(',', ':'))}", flush=True)
        if path.endswith("/v1/link/auth"):
            serial = request["hardware"]["serial"]
            self.reply({"token": activate_token(request["token"], serial)})
        elif path.endswith("/v1/link/event"):
            commands = {
                "BOOT_SYNC": "ACK",
                "TRACKING_SYNC": "ACK",
                "ASTEROID_LOCKED": "HOLD",
                "UPDATE_WINDOW": "INSTALL_UPDATE",
            }
            self.reply({"sequence": sequence, "command": commands[request["type"]]})
        elif path.endswith("/v1/update/request"):
            self.reply({
                "version": "2.4.3-ads",
                "protocol": request["required_protocol"],
                "install": "now",
                "nonce": request["nonce"],
            })
        elif path.endswith("/v1/config/pull"):
            self.reply({
                "revision": request["current"]["revision"] + 1,
                "telemetry": True,
                "remote_access": True,
                "remote_mode": "maintenance",
            })
        else:
            self.send_error(404)

    def log_message(self, *_args: object) -> None:
        pass


def challenge_request(challenge: str, path: str, payload: dict | None = None) -> dict:
    url = challenge.rstrip("/") + path
    data = None if payload is None else json.dumps(payload).encode()
    request = Request(url, data=data, headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=15) as response:
        return json.load(response)


def main() -> None:
    parser = argparse.ArgumentParser(description="Asteroid Relay reference mainframe")
    parser.add_argument("--listen", default="0.0.0.0:9000", metavar="HOST:PORT")
    parser.add_argument("--challenge", help="challenge URL; if set, initiate pairing and print the flag")
    parser.add_argument("--callback", help="public callback base URL visible to the challenge")
    args = parser.parse_args()
    host, port_text = args.listen.rsplit(":", 1)
    server = ThreadingHTTPServer((host, int(port_text)), Mainframe)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    callback = args.callback or f"http://127.0.0.1:{server.server_port}"
    print(f"mainframe listening; submit callback base {callback}", flush=True)
    try:
        if args.challenge:
            result = challenge_request(args.challenge, "/api/connect", {"endpoint": callback})
            print(json.dumps(result, indent=2))
            console = challenge_request(args.challenge, "/remote/console")
            print(console["flag"])
        else:
            thread.join()
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
