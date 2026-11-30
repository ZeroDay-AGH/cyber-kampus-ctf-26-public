import base64
import hashlib
import hmac
import os
import secrets
import time

from flask import Flask, jsonify, request, send_from_directory

BASE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(BASE, "flag.txt")) as f:
    FLAG = f.read().strip()
SECRET = os.environ.get("SECRET", "").encode() or secrets.token_bytes(32)

READER_LEFT = 40
READER_RIGHT = 560
MAX_ABS = 10_000_000
MIN_POINTS = 20
MAX_POINTS = 1000
MIN_MS = 600
MAX_MS = 650
MAX_SPEED_DEV = 0.05
TOKEN_TTL_MS = 60_000

app = Flask(__name__, static_folder="static", static_url_path="/static")
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024


def now_ms():
    return int(time.time() * 1000)


def b64e(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def b64d(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def sign(payload):
    return b64e(hmac.new(SECRET, payload, hashlib.sha256).digest())


def make_token():
    payload = f"{now_ms()}:{secrets.token_hex(8)}".encode()
    return f"{b64e(payload)}.{sign(payload)}"


def token_valid(token):
    try:
        p, sig = token.split(".")
        payload = b64d(p)
        if not hmac.compare_digest(sig, sign(payload)):
            return False
        start = int(payload.decode().split(":")[0])
    except Exception:
        return False
    return 0 <= now_ms() - start <= TOKEN_TTL_MS


def num(v, lo, hi):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v <= hi


def check(points):
    bad = "Bad read. Try again."
    if not isinstance(points, list):
        return bad
    if len(points) < MIN_POINTS:
        return "Not enough reads. Try again."
    if len(points) > MAX_POINTS:
        return "Too many reads. Try again."
    try:
        xs = [p["x"] for p in points]
        ts = [p["t"] for p in points]
    except (TypeError, KeyError):
        return bad
    if not all(num(v, -MAX_ABS, MAX_ABS) for v in xs + ts):
        return bad

    if xs[0] > READER_LEFT or xs[-1] < READER_RIGHT:
        return bad
    for i in range(1, len(points)):
        if xs[i] < xs[i - 1] or ts[i] <= ts[i - 1]:
            return bad

    dur = ts[-1] - ts[0]
    if dur < MIN_MS:
        return "Too fast. Try again."
    if dur > MAX_MS:
        return "Too slow. Try again."

    speeds = [(xs[i] - xs[i - 1]) / (ts[i] - ts[i - 1]) for i in range(1, len(points))]
    mean = sum(speeds) / len(speeds)
    if not mean > 0 or not max(abs(v - mean) for v in speeds) / mean < MAX_SPEED_DEV:
        return "Uneven swipe. Try again."

    return None


@app.errorhandler(413)
def too_large(_):
    return jsonify(ok=False, msg="Bad read. Try again."), 413


@app.get("/")
def index():
    return send_from_directory("static", "index.html")


@app.post("/api/swipe/start")
def swipe_start():
    return jsonify(attempt=make_token())


@app.post("/api/swipe")
def swipe():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("attempt"), str):
        return jsonify(ok=False, msg="Bad read. Try again."), 400
    if not token_valid(data["attempt"]):
        return jsonify(ok=False, msg="Card expired. Grab it again."), 400
    err = check(data.get("points"))
    if err:
        return jsonify(ok=False, msg=err)
    return jsonify(ok=True, msg="Accepted. Thank you.", flag=FLAG)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
