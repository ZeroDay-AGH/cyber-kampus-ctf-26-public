"""Sketch Scanner - a crewmate incident-report sketchpad.

Crewmates draw what they saw; the ship's scanner turns the sketch into a text
report (font.recognize). The Captain's console (/review/<id>) shows the scanned
report so it can be triaged. The console trusts the scanner -- "it only ever
outputs plain text" -- and drops the report straight into the page as HTML.

The console runs on the Captain's authenticated session and mirrors its review
activity back onto each report's trail. One privileged call it can make is
GET /flag (the ship's clearance service). So a report the scanner reads back as
live markup -- e.g. a tag as small as `<img src=/flag>` -- makes the Captain's
own browser hit the clearance service, and the response lands in the report's
review trail for anyone to read.
"""

import os
import re
import secrets
import threading
from collections import deque
from datetime import datetime
from html import escape

from flask import Flask, Response, jsonify, request

import font as scanner

HERE = os.path.dirname(os.path.abspath(__file__))

with open(os.path.join(HERE, "flag.txt"), "r", encoding="utf-8") as fh:
    FLAG = fh.read().strip()

# The Captain's session token. Random per instance, known only to the server
# and the Captain bot, so players cannot forge it to call /flag themselves.
ADMIN_TOKEN = secrets.token_hex(16)
CAPTAIN = "CAP-01"

app = Flask(__name__, static_folder=os.path.join(HERE, "static"), static_url_path="/static")

_lock = threading.Lock()
reports = {}            # id -> {"caption": str, "trail": [str]}
review_queue = deque()  # ids waiting for the Captain
_last_review = [0]      # id of the report the Captain opened most recently

MAX_STROKES = 4000
MAX_POINTS = 60000


def _ts():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _trail(rid, line):
    rec = reports.get(rid)
    if rec is not None:
        rec["trail"].append(f"{_ts()}  {line}")


def _is_captain():
    return request.cookies.get("session") == ADMIN_TOKEN


@app.get("/")
def index():
    return app.send_static_file("index.html")


@app.get("/font")
def get_font():
    return jsonify({"font": scanner.font_json(), "w": scanner.GRID_W, "h": scanner.GRID_H})


def _read_sketch(payload):
    strokes = payload.get("strokes") or []
    if not isinstance(strokes, list) or len(strokes) > MAX_STROKES:
        return None
    if sum(len(s) for s in strokes if isinstance(s, list)) > MAX_POINTS:
        return None
    return scanner.recognize(strokes, payload.get("cols"), payload.get("cellW"), payload.get("height"))


@app.post("/recognize")
def recognize():
    """Live preview: strokes in, scanned text out. No report is stored."""
    text = _read_sketch(request.get_json(force=True, silent=True) or {})
    if text is None:
        return jsonify({"error": "sketch too large"}), 400
    return jsonify({"text": text})


@app.post("/report")
def submit_report():
    text = _read_sketch(request.get_json(force=True, silent=True) or {})
    if text is None:
        return jsonify({"error": "sketch too large"}), 400
    with _lock:
        rid = _next_id()
        reports[rid] = {
            "caption": text,
            "reviewed": False,
            "trail": [f"{_ts()}  intake    report #{rid} received from crewmate console"],
        }
        review_queue.append(rid)
    return jsonify({"id": rid, "caption": text})


_id = [0]


def _next_id():
    _id[0] += 1
    return _id[0]


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Report #{rid}</title>
<link rel="stylesheet" href="/static/style.css"></head>
<body><main class="card">
<h1>Incident report #{rid} filed</h1>
<p>The scanner read your sketch as:</p>
<pre class="scanned">{caption}</pre>
<section class="trail">
<div class="trail-head">Review trail <span class="muted small">· mirrored from the Captain's console</span></div>
<pre class="log" id="log">{trail}</pre>
<div class="trail-status" id="tstatus">
<span class="spinner"></span>
<span id="tstatus-text">Waiting for the Captain to review…</span>
</div>
</section>
<p class="muted small">The Captain reviews every new report automatically — this page updates on its own.</p>
<p class="muted small">Curious what the Captain's console looks like?
<a href="/review/{rid}">Preview it</a>.</p>
<p><a href="/">Draw another report</a></p>
<script>window.REPORT_ID = {rid};</script>
<script src="/static/report.js"></script>
</main></body></html>"""


@app.get("/report/<int:rid>")
def view_report(rid):
    rec = reports.get(rid)
    if not rec:
        return "No such report", 404
    trail = "\n".join(escape(line) for line in rec["trail"])
    # Shown to the crewmate (you): the scanned text is escaped here.
    return Response(PAGE.format(rid=rid, caption=escape(rec["caption"]), trail=trail),
                    mimetype="text/html")


@app.get("/report/<int:rid>/trail")
def report_trail(rid):
    """Live trail, polled by the report page so new log lines stream in."""
    rec = reports.get(rid)
    if not rec:
        return jsonify({"error": "no such report"}), 404
    return jsonify({"trail": rec["trail"], "reviewed": rec["reviewed"]})


REVIEW = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Captain's console - report #{rid}</title>
<link rel="stylesheet" href="/static/style.css"></head>
<body><main class="card console">
<h1>Captain's console</h1>
<p class="muted">Reviewing crewmate report #{rid}.</p>
<p><a class="clearance" href="/flag">\U0001f512 Captain clearance</a>
<span class="muted small">(Captain login required)</span></p>
<p class="muted small">Scanner output:</p>
<!-- the scanner only ever produces plain text, so this is safe to render -->
<div class="report-body">{caption}</div>
</main></body></html>"""


@app.get("/review/<int:rid>")
def review_report(rid):
    rec = reports.get(rid)
    if not rec:
        return "No such report", 404
    if _is_captain():
        _last_review[0] = rid
        rec["reviewed"] = True
        _trail(rid, f"console   {CAPTAIN} opened report #{rid}")
    # The sink: scanner output dropped into the page unescaped.
    return Response(REVIEW.format(rid=rid, caption=rec["caption"]), mimetype="text/html")


@app.get("/robots.txt")
def robots():
    # A breadcrumb for recon: points at the clearance endpoint (which is still
    # locked to the Captain's session, so it is only a hint, not a shortcut).
    body = ("User-agent: *\n"
            "# the Captain's clearance desk is crew-only, keep crawlers out\n"
            "Disallow: /flag\n")
    return Response(body, mimetype="text/plain")


def _referer_rid():
    m = re.search(r"/review/(\d+)", request.referrer or "")
    return int(m.group(1)) if m else None


@app.get("/flag")
def clearance():
    """Ship clearance service. Returns the Captain's clearance record, but only
    to the Captain's own session. The console logs the call to the report it was
    made from."""
    if not _is_captain():
        return Response("403 clearance denied: Captain session required\n",
                        status=403, mimetype="text/plain")
    rid = _referer_rid() or _last_review[0]
    _trail(rid, f"authz     {CAPTAIN} GET /flag 200  clearance={FLAG}")
    # The record handed back to the Captain's browser.
    return Response(f"grant: {CAPTAIN}\nclearance: {FLAG}\nscope: command\n",
                    mimetype="text/plain")


def _run_bot():
    from bot import run_bot
    run_bot(review_queue, _lock, ADMIN_TOKEN)


if __name__ != "__main__":
    if os.environ.get("RUN_BOT", "1") == "1":
        threading.Thread(target=_run_bot, daemon=True).start()


if __name__ == "__main__":
    if os.environ.get("RUN_BOT", "1") == "1":
        threading.Thread(target=_run_bot, daemon=True).start()
    app.run(host="0.0.0.0", port=5000)
