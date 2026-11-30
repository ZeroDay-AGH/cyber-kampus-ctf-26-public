#!/usr/bin/env python3
"""selftest: checks player isolation and the Actions pipeline as a real player would see it.

Uses the first two players from players.csv (create them with `skeldctl.py add-random 2`).
  python3 scripts/selftest.py
"""
from __future__ import annotations

import base64
import csv
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import re  # noqa: E402
import secrets  # noqa: E402
import urllib.parse  # noqa: E402

import skeldctl  # noqa: E402
from skeldctl import BASE, ORG, PLAYERS_CSV, REPO_PREFIX, TEMPLATE  # noqa: E402

FAILS = 0


def req(method, path, user, pw, data=None, api=True):
    url = BASE + ("/api/v1" if api else "") + path
    r = urllib.request.Request(url, method=method)
    r.add_header("Authorization", "Basic " + base64.b64encode(f"{user}:{pw}".encode()).decode())
    if data is not None:
        r.add_header("Content-Type", "application/json")
        r.data = json.dumps(data).encode()
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            body = resp.read().decode(errors="replace")
            return resp.status, body
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")


def check(name, ok, detail=""):
    global FAILS
    print(("  PASS " if ok else "  FAIL ") + name + (f"  ({detail})" if detail and not ok else ""))
    if not ok:
        FAILS += 1


def post_register(nick):
    r = urllib.request.Request(BASE + "/register", method="POST",
                               data=urllib.parse.urlencode({"nick": nick}).encode())
    r.add_header("Content-Type", "application/x-www-form-urlencoded")
    try:
        with urllib.request.urlopen(r, timeout=60) as resp:
            return resp.status, resp.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def test_registration():
    print("registration panel (/register)")
    s, body = req("GET", "/register", "-", "-", api=False)
    check("form is served", s == 200 and 'name="nick"' in body, f"HTTP {s}")
    for bad in ("ab", "bad_nick", "-sus-", "a--b", "x" * 21, "admin", "mira-hq", "skeld-x", "<script>",
                "template", "gitea-actions", "metrics", "admin123", "mira-ops"):
        s, _ = post_register(bad)
        check(f"rejects nickname {bad!r}", s == 400, f"HTTP {s}")
    check("template repo still exists after the attempts", skeldctl.exists(f"/repos/{ORG}/{TEMPLATE}"))
    nick = "selftest-" + secrets.token_hex(3)
    s, body = post_register(nick)
    m = re.search(r'<code id="p">([^<]+)</code>', body)
    check("valid nickname creates an account", s == 200 and m, f"HTTP {s}")
    if not m:
        return
    pw = m.group(1)
    s, me = req("GET", "/user", nick, pw)
    check("new account can sign in", s == 200 and json.loads(me)["login"] == nick, f"HTTP {s}")
    s, body = req("GET", "/repos/search?limit=50", nick, pw)
    names = [r["full_name"] for r in json.loads(body).get("data", [])]
    check("new account sees exactly its own repo", names == [f"{ORG}/{REPO_PREFIX}{nick}"], str(names))
    s, body = post_register(nick)
    check("same nickname twice says it is taken", s == 400 and "already taken" in body, f"HTTP {s}")
    skeldctl.remove_player(nick)


def main():
    test_registration()
    rows = list(csv.DictReader(PLAYERS_CSV.open()))
    if len(rows) < 2:
        raise SystemExit("need >= 2 players in players.csv")
    a, b = rows[0], rows[1]
    A, PA, B = a["username"], a["password"], b["username"]
    repoA, repoB = REPO_PREFIX + A, REPO_PREFIX + B
    print(f"player A = {A}, player B = {B}")

    print("visibility")
    s, body = req("GET", "/repos/search?limit=50", A, PA)
    names = [r["full_name"] for r in json.loads(body).get("data", [])]
    check("repo search shows only own repo", names == [f"{ORG}/{repoA}"], str(names))
    s, body = req("GET", "/users/search?q=crewmate&limit=50", A, PA)
    users = [u["login"] for u in json.loads(body).get("data", [])] if s == 200 else []
    check("user search does not show other players", B not in users, str(users))
    check("other player's profile is hidden", req("GET", f"/users/{B}", A, PA)[0] == 404)
    check("other player's repo is hidden", req("GET", f"/repos/{ORG}/{repoB}", A, PA)[0] == 404)
    check("other player's issues are hidden", req("GET", f"/repos/{ORG}/{repoB}/issues", A, PA)[0] == 404)
    check("other player's action runs are hidden", req("GET", f"/repos/{ORG}/{repoB}/actions/tasks", A, PA)[0] == 404)
    check("template repo is hidden", req("GET", f"/repos/{ORG}/{TEMPLATE}", A, PA)[0] == 404)
    for page in ("/explore/repos", "/explore/users", "/explore/organizations", f"/{B}",
                 f"/{ORG}/{repoB}", f"/{ORG}/{repoB}/actions"):
        s, body = req("GET", page, A, PA, api=False)
        check(f"web {page} does not leak {B}", B not in body, f"HTTP {s}")

    print("no way to run own workflows")
    check("cannot create a repo", req("POST", "/user/repos", A, PA, {"name": "sus"})[0] in (403, 422))
    check("cannot create an org", req("POST", "/orgs", A, PA, {"username": f"sus-{A}"})[0] == 403)
    s, _ = req("POST", f"/repos/{ORG}/{repoA}/forks", A, PA, {})
    check("cannot fork", s in (403, 404, 409, 422), f"HTTP {s}")
    s, _ = req("POST", "/repos/migrate", A, PA, {"clone_addr": "https://example.com/x.git", "repo_name": "m"})
    check("cannot migrate", s in (403, 422), f"HTTP {s}")
    s, _ = req("POST", f"/repos/{ORG}/{repoA}/contents/pwn.txt", A, PA,
               {"content": base64.b64encode(b"x").decode(), "message": "x"})
    check("cannot push to own repo", s in (403, 404), f"HTTP {s}")
    s, _ = req("GET", f"/repos/{ORG}/{repoA}/actions/secrets", A, PA)
    check("cannot list secrets", s in (403, 404), f"HTTP {s}")
    s, _ = req("POST", f"/repos/{ORG}/{repoA}/hooks", A, PA,
               {"type": "gitea", "config": {"url": "http://x", "content_type": "json"}})
    check("cannot add webhooks", s in (403, 404), f"HTTP {s}")

    print("pipeline")
    s, body = req("GET", f"/repos/{ORG}/{repoA}/actions/tasks?limit=1", A, PA)
    prev = json.loads(body).get("workflow_runs", []) if s == 200 else []
    last_id = prev[0]["id"] if prev else 0
    report = "Room: Electrical\nSuspect: Red\nDetails: lights were cut"
    s, body = req("POST", f"/repos/{ORG}/{repoA}/issues", A, PA,
                  {"title": "Red is acting sus in electrical", "body": report})
    check("can open an issue in own repo", s == 201, f"HTTP {s} {body[:200]}")
    deadline = time.time() + 180
    status, run_id = None, None
    while time.time() < deadline:
        s, body = req("GET", f"/repos/{ORG}/{repoA}/actions/tasks?limit=1", A, PA)
        runs = json.loads(body).get("workflow_runs", []) if s == 200 else []
        if runs and runs[0]["id"] > last_id and runs[0]["status"] in ("success", "failure", "cancelled", "skipped"):
            status, run_id = runs[0]["status"], runs[0]["id"]
            break
        time.sleep(3)
    check("triage workflow finished with success", status == "success", f"status={status}")

    # A normal report must not leak the FLAG secret into the job log, raw or base64.
    flag = (skeldctl.SRC / "flag.txt").read_text().strip()
    log = ""
    if run_id:
        s, body = req("GET", f"/repos/{ORG}/{repoA}/actions/runs/{run_id}/jobs", A, PA)
        for job in (json.loads(body).get("jobs", []) if s == 200 else []):
            s, jl = req("GET", f"/repos/{ORG}/{repoA}/actions/jobs/{job['id']}/logs", A, PA)
            if s == 200:
                log += jl
    leaked = flag in log or base64.b64encode((flag + "\n").encode()).decode() in log
    check("normal report leaks no flag", not leaked and bool(log), f"log {len(log)}B")
    check("normal report dispatches the crew", "Crew dispatched" in log, "no dispatch line")

    print(f"\n{'ALL GOOD' if FAILS == 0 else f'{FAILS} FAILED'}")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
