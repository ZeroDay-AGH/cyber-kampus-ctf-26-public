#!/usr/bin/env python3
"""loadtest: many players opening issues at the same time.

For the test, every player repo temporarily gets a triage workflow that just sleeps
JOB_SECONDS (with the same `concurrency` block as the real one). Afterwards the real
template is pushed back (skeldctl sync-template).

  python3 scripts/loadtest.py                      # all players in players.csv, 1 issue each, 10 s jobs
  python3 scripts/loadtest.py --issues 3           # spam: 3 issues per player at once
  python3 scripts/loadtest.py --job-seconds 30 --no-restore

While it runs, each player also polls its own runs every 2 s (like a browser on the Actions page),
and `docker stats` is sampled for peak CPU/RAM of the SkeldHub containers.
"""
from __future__ import annotations

import argparse
import base64
import csv
import json
import statistics
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import skeldctl  # noqa: E402
from skeldctl import BASE, ORG, PLAYERS_CSV, REPO_PREFIX, SRC, api  # noqa: E402

LOAD_WF = """name: Comms triage

on:
  issues:
    types: [opened]

concurrency:
  group: triage
  cancel-in-progress: false

jobs:
  triage:
    runs-on: skeld
    steps:
      - name: Simulated work
        run: |
          echo "load test job"
          sleep {seconds}
          echo done
"""
WF_PATH = ".gitea/workflows/triage.yml"


def player_req(method, path, user, pw, data=None):
    r = urllib.request.Request(BASE + "/api/v1" + path, method=method)
    r.add_header("Authorization", "Basic " + base64.b64encode(f"{user}:{pw}".encode()).decode())
    if data is not None:
        r.add_header("Content-Type", "application/json")
        r.data = json.dumps(data).encode()
    t = time.time()
    try:
        with urllib.request.urlopen(r, timeout=60) as resp:
            return resp.status, resp.read(), time.time() - t
    except urllib.error.HTTPError as e:
        return e.code, e.read(), time.time() - t
    except Exception as e:  # timeouts, resets
        return 0, str(e).encode(), time.time() - t


def set_workflow(repo, content):
    cur = api("GET", f"/repos/{ORG}/{repo}/contents/{urllib.parse.quote(WF_PATH)}")
    api("PUT", f"/repos/{ORG}/{repo}/contents/{urllib.parse.quote(WF_PATH)}", {
        "content": base64.b64encode(content.encode()).decode(), "sha": cur["sha"],
        "message": "load test workflow", "branch": "main"})


def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() if s else None


def pct(values, p):
    if not values:
        return float("nan")
    values = sorted(values)
    return values[min(len(values) - 1, int(round(p / 100 * (len(values) - 1))))]


class Monitor(threading.Thread):
    """Samples `docker stats` for the compose project; keeps the peak per container."""

    def __init__(self):
        super().__init__(daemon=True)
        self.peak_mem, self.peak_cpu, self.stop = {}, {}, threading.Event()

    @staticmethod
    def mib(s):
        num = float("".join(c for c in s if c.isdigit() or c == "."))
        unit = s.lstrip("0123456789.").strip()
        return num * {"B": 1 / 2**20, "KiB": 1 / 1024, "MiB": 1, "GiB": 1024}.get(unit, 1)

    def run(self):
        while not self.stop.is_set():
            try:
                out = subprocess.run(
                    ["docker", "stats", "--no-stream", "--format", "{{json .}}"],
                    capture_output=True, text=True, timeout=20).stdout
                for line in out.splitlines():
                    d = json.loads(line)
                    if not d["Name"].startswith("skeldhub-"):
                        continue
                    name = d["Name"].removeprefix("skeldhub-").removesuffix("-1")
                    self.peak_mem[name] = max(self.peak_mem.get(name, 0), self.mib(d["MemUsage"].split("/")[0]))
                    self.peak_cpu[name] = max(self.peak_cpu.get(name, 0), float(d["CPUPerc"].rstrip("%")))
            except Exception:
                pass
            self.stop.wait(2)


def oom_and_restarts():
    out = subprocess.run(["docker", "ps", "-a", "--filter", "label=com.docker.compose.project=skeldhub",
                          "--format", "{{.Names}}"], capture_output=True, text=True).stdout.split()
    res = {}
    for n in out:
        d = json.loads(subprocess.run(["docker", "inspect", n], capture_output=True, text=True).stdout)[0]
        res[n.removeprefix("skeldhub-").removesuffix("-1")] = (d["State"]["OOMKilled"], d["RestartCount"])
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--job-seconds", type=int, default=10)
    ap.add_argument("--issues", type=int, default=1, help="issues per player, opened at once")
    ap.add_argument("--timeout", type=int, default=900)
    ap.add_argument("--no-restore", action="store_true", help="keep the load workflow afterwards")
    ap.add_argument("--no-monitor", action="store_true")
    a = ap.parse_args()

    players = list(csv.DictReader(PLAYERS_CSV.open()))
    repos = {p["username"]: REPO_PREFIX + p["username"] for p in players}
    print(f"[*] {len(players)} players, {a.issues} issue(s) each, {a.job_seconds}s jobs")

    print("[*] installing load workflow")
    for repo in repos.values():
        set_workflow(repo, LOAD_WF.format(seconds=a.job_seconds))
    time.sleep(3)

    mon = Monitor()
    if not a.no_monitor:
        mon.start()

    go = threading.Barrier(len(players))
    done = threading.Event()
    create_results = []
    poll_stats = Counter()
    lock = threading.Lock()

    def player(p):
        u, pw, repo = p["username"], p["password"], repos[p["username"]]
        go.wait()
        for i in range(a.issues):
            code, _, dt = player_req("POST", f"/repos/{ORG}/{repo}/issues", u, pw, {"title": f"load {i}"})
            with lock:
                create_results.append((code, dt))
        while not done.is_set():  # browser-like polling of own runs
            code, _, dt = player_req("GET", f"/repos/{ORG}/{repo}/actions/runs?limit=5", u, pw)
            with lock:
                poll_stats["ok" if code == 200 else f"http_{code}"] += 1
                poll_stats["slow_over_2s"] += dt > 2
            done.wait(2)

    t0 = time.time()
    threads = [threading.Thread(target=player, args=(p,), daemon=True) for p in players]
    for t in threads:
        t.start()

    expected = len(players) * a.issues
    print(f"[*] {expected} issues opened, waiting for all runs to finish")
    runs = {}
    while time.time() - t0 < a.timeout:
        runs = {}
        for repo in repos.values():
            data = api("GET", f"/repos/{ORG}/{repo}/actions/runs?limit=50") or {}
            runs[repo] = data.get("workflow_runs", [])
        total = sum(len(v) for v in runs.values())
        active = sum(r["status"] != "completed" for v in runs.values() for r in v)
        print(f"    t={time.time() - t0:5.0f}s runs={total} active={active}", flush=True)
        if total >= expected and active == 0:
            break
        time.sleep(5)
    makespan = time.time() - t0
    done.set()
    mon.stop.set()

    all_runs = [r for v in runs.values() for r in v]
    concl = Counter(r.get("conclusion") or r["status"] for r in all_runs)
    waits = [ts(r["started_at"]) - ts(r["created_at"]) for r in all_runs
             if r.get("conclusion") == "success" and r.get("started_at")]
    durs = [ts(r["completed_at"]) - ts(r["started_at"]) for r in all_runs
            if r.get("conclusion") == "success" and r.get("completed_at") and r.get("started_at")]
    per_player_success = Counter(repo for repo, v in runs.items() for r in v if r.get("conclusion") == "success")

    codes = Counter(c for c, _ in create_results)
    lat = [dt for _, dt in create_results]
    print("\n===== RESULT =====")
    print(f"issues created: {dict(codes)}  (latency avg {statistics.mean(lat):.2f}s, max {max(lat):.2f}s)")
    print(f"runs: {len(all_runs)}  by result: {dict(concl)}")
    print(f"wait issue->job start: avg {statistics.mean(waits):.1f}s  p50 {pct(waits, 50):.0f}s  "
          f"p95 {pct(waits, 95):.0f}s  max {max(waits):.0f}s" if waits else "no successful runs")
    if durs:
        print(f"job duration: avg {statistics.mean(durs):.1f}s  max {max(durs):.0f}s")
    print(f"successful runs per player: max {max(per_player_success.values(), default=0)}")
    print(f"all done after {makespan:.0f}s")
    print(f"player polling: {dict(poll_stats)}")
    if not a.no_monitor:
        print("peak RAM (MiB):", {k: round(v) for k, v in sorted(mon.peak_mem.items())})
        print("peak CPU (%):  ", {k: round(v) for k, v in sorted(mon.peak_cpu.items())})
        print("OOMKilled / restarts:", oom_and_restarts())

    if not a.no_restore:
        print("[*] restoring real workflow")
        skeldctl.cmd_sync_template(None)


if __name__ == "__main__":
    main()
