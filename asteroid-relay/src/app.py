#!/usr/bin/env python3
"""Asteroid Relay challenge service (standard library only)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import http.client
import ipaddress
import json
import os
import secrets
import socket
import ssl
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit


FLAG = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "flag.txt")).read().strip()
ALLOW_PRIVATE = os.environ.get("ALLOW_PRIVATE_CALLBACKS", "0") == "1"
PORT = int(os.environ.get("PORT", "8080"))
MAX_BODY = 32 * 1024
CALLBACK_TIMEOUT = 4.0
PAIRING_RATE_LIMIT = 30
PAIRING_RATE_WINDOW = 60.0


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def jwt_sign(header: dict, payload: dict, key: bytes) -> str:
    signing_input = f"{b64url(json.dumps(header, separators=(',', ':')).encode())}.{b64url(json.dumps(payload, separators=(',', ':')).encode())}"
    signature = hmac.new(key, signing_input.encode(), hashlib.sha256).digest()
    return f"{signing_input}.{b64url(signature)}"


def jwt_verify(token: str, key: bytes) -> tuple[dict, dict]:
    try:
        encoded_header, encoded_payload, encoded_signature = token.split(".")
        header = json.loads(b64decode(encoded_header))
        payload = json.loads(b64decode(encoded_payload))
        signature = b64decode(encoded_signature)
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        raise ProtocolError("AUTH_TOKEN_MALFORMED", "response token is not a valid compact JWT") from exc
    if header.get("alg") != "HS256" or header.get("typ") != "JWT":
        raise ProtocolError("AUTH_ALGORITHM_REJECTED", "legacy pairing only accepts tokens signed the way the unit signs its own")
    expected = hmac.new(key, f"{encoded_header}.{encoded_payload}".encode(), hashlib.sha256).digest()
    if not hmac.compare_digest(signature, expected):
        raise ProtocolError(
            "AUTH_SIGNATURE_REJECTED",
            "service note L-17: legacy key format is unit:<lowercase hardware serial>",
        )
    return header, payload


class ProtocolError(Exception):
    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code = code
        self.detail = detail


@dataclass
class UnitState:
    serial: str = field(default_factory=lambda: f"ADS-{secrets.token_hex(4).upper()}")
    lock: threading.Lock = field(default_factory=threading.Lock)
    rate_lock: threading.Lock = field(default_factory=threading.Lock)
    attempt_times: deque[float] = field(default_factory=deque)
    remote_enabled: bool = False
    active_trace: list[dict] = field(default_factory=list)
    last_result: dict = field(default_factory=lambda: {
        "status": "idle",
        "code": "DETACHED",
        "detail": "Defense unit is waiting for a mainframe endpoint.",
        "trace": [],
    })


STATE = UnitState()


def consume_pairing_slot() -> bool:
    now = time.monotonic()
    cutoff = now - PAIRING_RATE_WINDOW
    with STATE.rate_lock:
        while STATE.attempt_times and STATE.attempt_times[0] <= cutoff:
            STATE.attempt_times.popleft()
        if len(STATE.attempt_times) >= PAIRING_RATE_LIMIT:
            return False
        STATE.attempt_times.append(now)
        return True


def is_public_ip(text: str) -> bool:
    ip = ipaddress.ip_address(text.split("%", 1)[0])
    # is_global also excludes shared CGNAT (100.64/10), IPv6 ULA and other
    # special-use ranges which are neither is_private nor safely Internet-routable.
    return ip.is_global and not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def connect_pinned(ips: list[str], port: int, timeout: float) -> socket.socket:
    # Only addresses that passed validation are tried, in order. Instances often
    # have no IPv6 route, so a host with AAAA records must fall through to IPv4.
    error: OSError | None = None
    for ip in ips:
        try:
            return socket.create_connection((ip, port), timeout)
        except OSError as exc:
            error = exc
    raise error or OSError("no callback address")


class PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, host: str, port: int, ips: list[str], timeout: float):
        super().__init__(host, port, timeout=timeout)
        self._pinned_ips = ips

    def connect(self) -> None:
        self.sock = connect_pinned(self._pinned_ips, self.port, self.timeout)


class PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, host: str, port: int, ips: list[str], timeout: float):
        super().__init__(host, port, timeout=timeout, context=ssl.create_default_context())
        self._pinned_ips = ips

    def connect(self) -> None:
        raw = connect_pinned(self._pinned_ips, self.port, self.timeout)
        self.sock = self._context.wrap_socket(raw, server_hostname=self.host)


class CallbackClient:
    def __init__(self, endpoint: str):
        parsed = urlsplit(endpoint.strip())
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ProtocolError("ENDPOINT_INVALID", "use an absolute http:// or https:// URL")
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ProtocolError("ENDPOINT_INVALID", "credentials, query strings and fragments are not accepted")
        try:
            port = parsed.port or (443 if parsed.scheme == "https" else 80)
        except ValueError as exc:
            raise ProtocolError("ENDPOINT_INVALID", "invalid callback port") from exc
        if not ALLOW_PRIVATE and port not in {80, 443}:
            raise ProtocolError("ENDPOINT_PORT_BLOCKED", "public callbacks are limited to standard HTTP(S) ports 80 and 443")
        try:
            resolved = {
                item[4][0]
                for item in socket.getaddrinfo(parsed.hostname, port, type=socket.SOCK_STREAM)
            }
        except socket.gaierror as exc:
            raise ProtocolError("ENDPOINT_DNS_FAILED", "callback hostname could not be resolved") from exc
        # IPv4 first: a plain string sort put e.g. "2a05:..." before "3.126..." and
        # the IPv6-less instance network then failed with "Network is unreachable".
        allowed = sorted((ip for ip in resolved if ALLOW_PRIVATE or is_public_ip(ip)),
                         key=lambda ip: (ipaddress.ip_address(ip.split("%", 1)[0]).version, ip))
        if not allowed:
            raise ProtocolError("ENDPOINT_BLOCKED", "callback resolves to a private, local or reserved address")
        self.scheme = parsed.scheme
        self.host = parsed.hostname
        self.port = port
        self.ips = allowed
        self.prefix = parsed.path.rstrip("/")

    def request(self, method: str, suffix: str, body: dict, sequence: int) -> dict:
        path = (self.prefix + suffix) or "/"
        encoded = json.dumps(body, separators=(",", ":")).encode()
        cls = PinnedHTTPSConnection if self.scheme == "https" else PinnedHTTPConnection
        conn = cls(self.host, self.port, self.ips, CALLBACK_TIMEOUT)
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Content-Length": str(len(encoded)),
            "User-Agent": f"ADS-MK4/{STATE.serial}",
            "X-ADS-Sequence": str(sequence),
            "Connection": "close",
        }
        try:
            conn.request(method, path, body=encoded, headers=headers)
            response = conn.getresponse()
            raw = response.read(MAX_BODY + 1)
        except (OSError, ssl.SSLError, http.client.HTTPException) as exc:
            raise ProtocolError("CALLBACK_UNREACHABLE", f"{method} {suffix}: {type(exc).__name__}") from exc
        finally:
            conn.close()
        if len(raw) > MAX_BODY:
            raise ProtocolError("CALLBACK_TOO_LARGE", f"{method} {suffix}: response exceeds 32 KiB")
        if response.status != 200:
            raise ProtocolError("CALLBACK_BAD_STATUS", f"{method} {suffix}: expected HTTP 200, received {response.status}")
        try:
            value = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ProtocolError("CALLBACK_BAD_JSON", f"{method} {suffix}: response is not JSON") from exc
        if not isinstance(value, dict):
            raise ProtocolError("CALLBACK_BAD_JSON", f"{method} {suffix}: expected a JSON object")
        return value


def require_exact(value: object, expected: object, code: str, detail: str) -> None:
    if value != expected:
        raise ProtocolError(code, detail)


UPDATE_FIELDS = ("version", "protocol", "install", "nonce")


def check_update_manifest(update: dict, nonce: str) -> None:
    """Report every problem with the update manifest at once, as hints rather than values."""
    problems = []
    missing = [name for name in UPDATE_FIELDS if name not in update]
    if missing:
        problems.append(f"manifest is missing {', '.join(missing)}")
    extra = sorted(set(update) - set(UPDATE_FIELDS))
    if extra:
        problems.append(f"manifest has fields the unit does not know: {', '.join(extra)}")
    if "version" in update and update["version"] != "2.4.3-ads":
        problems.append("version rejected; not every compatible build was made for an ADS unit")
    if "protocol" in update and update["protocol"] != 7:
        problems.append("protocol rejected; the unit told you which protocol it needs")
    if "install" in update and update["install"] != "now":
        problems.append("install rejected; say when to install, and the maintenance window will not stay open")
    if "nonce" in update and update["nonce"] != nonce:
        problems.append("nonce does not match this update request")
    if problems:
        raise ProtocolError("UPDATE_MANIFEST_REJECTED", "; ".join(problems))


def run_pairing(endpoint: str) -> dict:
    trace: list[dict] = []
    STATE.active_trace = trace
    client = CallbackClient(endpoint)
    nonce = secrets.token_urlsafe(12)
    sequence = secrets.randbelow(7000) + 1000
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT", "kid": f"legacy/{STATE.serial}"}
    claims = {
        "iss": f"ads/{STATE.serial}",
        "aud": "ship-mainframe",
        "scope": "pair",
        "state": "detached",
        "nonce": nonce,
        "iat": now,
    }
    key = f"unit:{STATE.serial.lower()}".encode()
    challenge_token = jwt_sign(header, claims, key)

    def call(path: str, payload: dict) -> dict:
        nonlocal sequence
        current = sequence
        response = client.request("POST", path, payload, current)
        trace.append({"sequence": current, "request": path, "result": "HTTP 200"})
        sequence += 1
        return response

    auth = call("/v1/link/auth", {
        "type": "PAIRING_CHALLENGE",
        "hardware": {"model": "ADS-MK4", "serial": STATE.serial},
        "token": challenge_token,
    })
    response_token = auth.get("token")
    if not isinstance(response_token, str):
        raise ProtocolError("AUTH_RESPONSE_MISSING", "POST /v1/link/auth must return JSON with a token field")
    response_header, response_claims = jwt_verify(response_token, key)
    require_exact(response_header.get("kid"), header["kid"], "AUTH_KEY_ID_CHANGED", "JWT kid must be preserved")
    for name in ("iss", "aud", "scope", "nonce", "iat"):
        require_exact(response_claims.get(name), claims[name], "AUTH_CLAIMS_CHANGED", f"JWT claim {name!r} must be preserved")
    require_exact(response_claims.get("state"), "on", "AUTH_STATE_REJECTED",
                  "an authenticated unit must not stay detached; its state works like a power switch")
    expires = response_claims.get("exp")
    if not isinstance(expires, int):
        raise ProtocolError("AUTH_EXPIRY_REJECTED", "signed token needs an expiry")
    if expires <= now:
        raise ProtocolError("AUTH_EXPIRY_REJECTED", "signed token has already expired")
    if expires > now + 120:
        raise ProtocolError("AUTH_EXPIRY_REJECTED", "signed token lives too long; pairing tokens are short-lived")

    # (event, expected command, protocol block sent with it, hint shown when the command is wrong)
    events = (
        ("BOOT_SYNC", "ACK", {"delivery": "at_least_once", "ack_required": True},
         "this delivery is waiting to be acknowledged"),
        ("TRACKING_SYNC", "ACK", {"delivery": "at_least_once", "ack_required": True},
         "this delivery is waiting to be acknowledged"),
        ("ASTEROID_LOCKED", "HOLD", {"safety_interlock": "hold_until_maintenance"},
         "the safety interlock decides what the weapon may do right now"),
        ("UPDATE_WINDOW", "INSTALL_UPDATE", {"maintenance_window": "open", "pending_action": "firmware_install"},
         "tell the unit to carry out the pending action; commands are written like the event names"),
    )
    for event, expected_command, protocol, hint in events:
        event_response = call("/v1/link/event", {
            "type": event,
            "sequence": sequence,
            "protocol": protocol,
            "telemetry": {
                "asteroid_distance_m": 18420 - (sequence % 17) * 113,
                "intercept_window_ms": 850 if event == "UPDATE_WINDOW" else None,
                "firmware": "2.4.1",
            },
        })
        require_exact(
            event_response.get("sequence"), sequence - 1,
            "EVENT_SEQUENCE_REJECTED",
            f"{event}: echo the X-ADS-Sequence value as integer field sequence",
        )
        command = event_response.get("command")
        if not isinstance(command, str):
            raise ProtocolError("EVENT_COMMAND_MISSING", f"{event}: the unit expects a command in reply to each event")
        require_exact(
            command, expected_command,
            "EVENT_COMMAND_REJECTED",
            f"{event}: command {command!r} rejected; {hint}",
        )

    update = call("/v1/update/request", {
        "type": "FIRMWARE_UPDATE_REQUEST",
        "current": "2.4.1",
        "compatible": ["2.4.2", "2.4.3-ads"],
        "required_protocol": 7,
        "nonce": nonce,
    })
    check_update_manifest(update, nonce)

    config = call("/v1/config/pull", {
        "type": "CONFIG_UPDATE_REQUEST",
        "sequence": sequence,
        "current": {
            "revision": 7,
            "telemetry": True,
            "remote_access": False,
        },
        "capabilities": ["telemetry", "targeting"],
        "reserved_capability_slots": 1,
    })
    if config.get("revision") != 8:
        raise ProtocolError("CONFIG_REVISION_REJECTED", "configuration revision must advance")
    if config.get("telemetry") is not True:
        raise ProtocolError("CONFIG_TELEMETRY_REJECTED", "telemetry must remain enabled")
    if config.get("remote_access") is not True:
        raise ProtocolError(
            "CONFIG_INCOMPLETE",
            "update accepted, but the control listener stayed closed; dormant option remote_access can occupy the reserved capability slot",
        )
    if config.get("remote_mode") != "maintenance":
        raise ProtocolError(
            "CONFIG_REMOTE_MODE_REJECTED",
            "remote_access requires a remote_mode that allows maintenance work",
        )
    STATE.remote_enabled = True
    return {
        "status": "linked",
        "code": "REMOTE_LISTENER_ONLINE",
        "detail": "ADS-MK4 is online. Maintenance listener mounted at GET /remote/console.",
        "trace": trace,
    }


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Asteroid Gun</title>
<style>
:root{color-scheme:dark;--fg:#4dff6a;--dim:#2aa846;--field:#00280c;--red:#ff5555;--terminal:"PxPlus IBM VGA8","Perfect DOS VGA 437","Fixedsys Excelsior","Lucida Console","Courier New",monospace}*{box-sizing:border-box}body{margin:0;min-height:100vh;overflow:hidden;background:#030408;color:var(--fg);font:15px/1.5 var(--terminal)}
.space{position:fixed;inset:0;overflow:hidden;background:radial-gradient(circle at 20% 25%,#fff 0 1px,transparent 1.5px),radial-gradient(circle at 75% 18%,#a8b7d6 0 1px,transparent 1.5px),radial-gradient(circle at 82% 74%,#fff 0 1px,transparent 1.5px),radial-gradient(circle at 38% 80%,#8390aa 0 1px,transparent 1.5px);background-size:190px 190px,270px 270px,220px 220px,320px 320px}
.asteroid{position:absolute;left:-18vw;top:var(--top);width:var(--size);height:var(--size);clip-path:polygon(19% 3%,55% 0,89% 18%,100% 53%,82% 88%,45% 100%,11% 81%,0 42%);background:radial-gradient(circle at 27% 31%,#272a30 0 8%,transparent 9%),radial-gradient(circle at 68% 66%,#1e2025 0 12%,transparent 13%),linear-gradient(135deg,#777b84,#3a3d44 52%,#181a1f);filter:drop-shadow(8px 12px 8px #0009);opacity:.76;animation:fly var(--speed) linear var(--delay) infinite;will-change:transform}
@keyframes fly{to{transform:translate(140vw,var(--drop)) rotate(620deg)}}
.a1{--size:78px;--top:10%;--drop:34vh;--speed:24s;--delay:-9s}.a2{--size:34px;--top:27%;--drop:-8vh;--speed:16s;--delay:-2s}.a3{--size:110px;--top:67%;--drop:-38vh;--speed:31s;--delay:-21s}.a4{--size:48px;--top:86%;--drop:-22vh;--speed:20s;--delay:-13s}.a5{--size:24px;--top:48%;--drop:31vh;--speed:13s;--delay:-8s}.a6{--size:62px;--top:4%;--drop:68vh;--speed:27s;--delay:-19s}
main{position:relative;z-index:2;min-height:100vh;display:grid;place-items:center;width:min(680px,calc(100% - 32px));margin:auto}.hud{width:100%;padding:20px 22px 18px;background:#00160acc;border:4px double var(--fg);border-radius:0;box-shadow:12px 12px 0 #000000b3}.failure{margin:14px 0 16px;padding:2px 8px;background:var(--fg);color:#001405;font-weight:700;letter-spacing:.04em}
.faults{margin:0;padding:0 0 12px;border-bottom:1px dashed var(--dim);color:var(--dim);font:14px/1.6 var(--terminal)}.faults span{display:block}form{display:flex;gap:10px;width:100%}label{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}input{min-width:0;flex:1;border:1px solid var(--dim);border-radius:0;background:var(--field);color:var(--fg);caret-color:var(--fg);padding:7px 9px;font:15px var(--terminal)}input::placeholder{color:#1d7a33}input:focus{outline:none;border-color:var(--fg);background:#003812}button{border:0;border-radius:0;background:var(--fg);color:#001405;padding:0 16px;font:700 14px var(--terminal);text-transform:uppercase;letter-spacing:.06em;cursor:pointer}button:hover,button:focus-visible{background:#9dffad;outline:none}button:disabled{background:var(--dim);cursor:progress}
output{display:block;min-height:22px;margin-top:12px;color:var(--fg);font:14px/1.5 var(--terminal);overflow-wrap:anywhere}.error{color:var(--red)}.success{color:#b6ffc2}@media(max-width:560px){.hud{padding:16px 14px;box-shadow:8px 8px 0 #000000b3}form{flex-direction:column}button{height:38px}}
@media(prefers-reduced-motion:reduce){.asteroid{animation-play-state:paused}}
</style></head><body><div class="space" aria-hidden="true"><i class="asteroid a1"></i><i class="asteroid a2"></i><i class="asteroid a3"></i><i class="asteroid a4"></i><i class="asteroid a5"></i><i class="asteroid a6"></i></div>
<main><section class="hud"><div id="faults" class="faults" aria-label="connection errors"></div><p class="failure">ERROR: CONNECTION FAILED TO CENTRAL COMPUTER</p><form id="pair"><label for="endpoint">new central computer endpoint</label><input id="endpoint" name="endpoint" type="url" placeholder="new central computer endpoint" required autocomplete="off"><button id="connect" type="submit">connect</button></form><output id="result" for="endpoint"></output></section></main>
<script>
const form=document.querySelector('#pair'),button=document.querySelector('#connect'),result=document.querySelector('#result'),faults=document.querySelector('#faults');
const hex=n=>Math.floor(Math.random()*n).toString(16).toUpperCase().padStart(4,'0');faults.replaceChildren(...[`ERR 0x${hex(65536)}  CENTRAL_LINK_TIMEOUT`,`BUS ${hex(4096)}:${hex(256)}  CONTROL_NODE_UNREACHABLE`,`AUTH/${hex(65536)}  NO CARRIER · RETRY HALTED`].map(t=>{const s=document.createElement('span');s.textContent=t;return s}));
function render(data){result.textContent=`${data.code||'UNKNOWN'} — ${data.detail||''}`;result.className=data.status==='linked'?'success':data.status==='error'?'error':''}
form.addEventListener('submit',async e=>{e.preventDefault();button.disabled=true;button.textContent='…';result.textContent='connecting…';result.className='';try{const response=await fetch('/api/connect',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({endpoint:form.endpoint.value})});render(await response.json())}catch(e){render({status:'error',code:'LOCAL_UI_ERROR',detail:String(e)})}finally{button.disabled=false;button.textContent='connect'}});
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    server_version = "ADS-MK4"

    def send_bytes(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status: int, value: dict) -> None:
        self.send_bytes(status, json.dumps(value, separators=(",", ":")).encode(), "application/json; charset=utf-8")

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path == "/":
            body = PAGE.encode()
            self.send_bytes(200, body, "text/html; charset=utf-8")
        elif path == "/api/status":
            self.send_json(200, STATE.last_result)
        elif path == "/remote/console" and STATE.remote_enabled:
            self.send_json(200, {
                "listener": "ADS-MK4 maintenance console",
                "serial": STATE.serial,
                "weapons": "online",
                "flag": FLAG,
            })
        else:
            self.send_json(404, {"error": "route not found"})

    def do_POST(self) -> None:
        if urlsplit(self.path).path != "/api/connect":
            self.send_json(404, {"error": "route not found"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 4096:
                raise ProtocolError("REQUEST_INVALID", "request body must be between 1 and 4096 bytes")
            data = json.loads(self.rfile.read(length))
            endpoint = data.get("endpoint") if isinstance(data, dict) else None
            if not isinstance(endpoint, str) or len(endpoint) > 1024:
                raise ProtocolError("ENDPOINT_INVALID", "endpoint must be a URL string of at most 1024 characters")
        except (ValueError, json.JSONDecodeError, ProtocolError) as exc:
            error = exc if isinstance(exc, ProtocolError) else ProtocolError("REQUEST_INVALID", "invalid JSON request")
            self.send_json(400, {"status": "error", "code": error.code, "detail": error.detail, "trace": []})
            return
        if not consume_pairing_slot():
            self.send_json(429, {
                "status": "error",
                "code": "PAIRING_RATE_LIMITED",
                "detail": "too many pairing attempts; wait before retrying",
                "trace": [],
            })
            return
        if not STATE.lock.acquire(blocking=False):
            self.send_json(409, {"status": "error", "code": "PAIRING_BUSY", "detail": "another pairing sequence is running", "trace": []})
            return
        STATE.remote_enabled = False
        try:
            result = run_pairing(endpoint)
            status = 200
        except ProtocolError as exc:
            result = {
                "status": "error",
                "code": exc.code,
                "detail": exc.detail,
                "trace": list(STATE.active_trace),
            }
            status = 422
        except Exception:
            result = {"status": "error", "code": "UNIT_INTERNAL_FAULT", "detail": "recovery controller faulted safely", "trace": []}
            status = 500
        finally:
            STATE.last_result = result
            STATE.lock.release()
        self.send_json(status, result)

    def log_message(self, *_args: object) -> None:
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
