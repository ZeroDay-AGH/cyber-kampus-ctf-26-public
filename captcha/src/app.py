import hashlib
import json
import os
import secrets
import threading
import time
from pathlib import Path

from flask import Flask, abort, jsonify, render_template, request, send_file

BASE = Path(__file__).parent
CHALLENGE_DIR = Path(os.environ.get("CHALLENGE_DIR", BASE / "challenges"))
FLAG_FILE = Path(os.environ.get("FLAG_FILE", BASE / "flag.txt"))
FLAG = os.environ.get("FLAG") or FLAG_FILE.read_text(encoding="utf-8").strip()
NUM_QUESTIONS = int(os.environ.get("NUM_QUESTIONS", "7"))
TIME_LIMIT = float(os.environ.get("TIME_LIMIT", "3"))      # seconds, measured server-side
SESSION_TTL = 120                                           # unused rounds expire
MAX_ROUNDS = 10000                                          # cap on open rounds (memory)

app = Flask(__name__)

# answers.json: {"plik1.webm": "ODPOWIEDZ", "plik2.webm": "INNA", ...}
ANSWERS = json.loads((CHALLENGE_DIR / "answers.json").read_text(encoding="utf-8"))
POOL = [name for name in ANSWERS if (CHALLENGE_DIR / name).is_file()]
if not POOL:
    raise SystemExit(f"Brak filmów w {CHALLENGE_DIR} (sprawdź answers.json)")
NUM_QUESTIONS = min(NUM_QUESTIONS, len(POOL))
# stable per-video token: sha256 of the file bytes (never derived from the answer)
TOKEN = {name: hashlib.sha256((CHALLENGE_DIR / name).read_bytes()).hexdigest() for name in POOL}

rng = secrets.SystemRandom()
rounds = {}   # round_id -> {"started": t, "files": [...], "tokens": {token: file}}
lock = threading.Lock()


def norm(s):
    return "".join(str(s).split()).upper()


def cleanup():
    now = time.monotonic()
    for rid in [r for r, v in rounds.items() if now - v["started"] > SESSION_TTL]:
        rounds.pop(rid, None)
    while len(rounds) >= MAX_ROUNDS:                       
        rounds.pop(next(iter(rounds)))


@app.get("/")
def index():
    return render_template("index.html", n=NUM_QUESTIONS, limit=TIME_LIMIT)


@app.post("/api/new")
def new_round():
    files = rng.sample(POOL, NUM_QUESTIONS)
    tokens = {TOKEN[f]: f for f in files}
    rid = secrets.token_urlsafe(16)
    with lock:
        cleanup()
        rounds[rid] = {"started": time.monotonic(), "files": files, "tokens": tokens}
    return jsonify(id=rid, videos=[f"/v/{rid}/{t}" for t in tokens], limit=TIME_LIMIT)


@app.get("/v/<rid>/<token>")
def video(rid, token):
    r = rounds.get(rid)
    if not r or token not in r["tokens"]:
        abort(404)
    resp = send_file(CHALLENGE_DIR / r["tokens"][token], mimetype="video/webm",
                     download_name="captcha.webm", conditional=True, etag=False,
                     last_modified=None)
    resp.headers["Cache-Control"] = "no-store"
    resp.headers.pop("Last-Modified", None)                
    return resp


@app.post("/api/submit")
def submit():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}
    with lock:
        r = rounds.pop(data.get("id", ""), None)        
    if not r:
        return jsonify(ok=False, msg="Unknown or expired round."), 400
    elapsed = time.monotonic() - r["started"]
    answers = data.get("answers") or []
    if not isinstance(answers, list) or len(answers) != len(r["files"]):
        return jsonify(ok=False, msg="Wrong number of answers."), 400
    correct = sum(norm(a) == norm(ANSWERS[f]) for a, f in zip(answers, r["files"]))
    if correct != len(r["files"]):
        return jsonify(ok=False, msg=f"Tasks completed: {correct}/{len(r['files'])}. You were ejected.",
                       elapsed=round(elapsed, 3))
    if elapsed > TIME_LIMIT:
        return jsonify(ok=False, msg=f"All tasks correct, but it took you {elapsed:.2f} s (limit {TIME_LIMIT:g} s). "
                                     f"Too slow for a crewmate. You are the impostor.",
                       elapsed=round(elapsed, 3))
    return jsonify(ok=True, msg="Welcome, crewmate.", flag=FLAG, elapsed=round(elapsed, 3))


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")))
