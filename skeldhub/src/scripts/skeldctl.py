#!/usr/bin/env python3
"""skeldctl: manage SkeldHub players (stdlib only).

  skeldctl.py bootstrap              org + template repo + Actions token clamp (run once)
  skeldctl.py add-player NAME [-p PASS]
  skeldctl.py add-random N           N random crewmates, credentials -> players.csv
  skeldctl.py remove-player NAME
  skeldctl.py list
  skeldctl.py sync-template          push template-repo/ files to every player repo
  skeldctl.py avatars                (re)set crewmate avatars for all players + org logo
  skeldctl.py reset-password NAME    new random password for a player (prints it)

Settings come from src/.env (ADMIN_USER, ADMIN_PASSWORD, ROOT_URL / SKELDHUB_URL).
Normally called through ../skeldhub.sh.
"""
from __future__ import annotations

import argparse
import base64
import csv
import http.cookiejar
import json
import os
import re
import secrets
import string
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
ORG = "mira-hq"
TEMPLATE = "skeld-template"
REPO_PREFIX = "skeld-"
EMAIL_DOMAIN = "skeldhub.invalid"
PLAYERS_CSV = Path(os.environ.get("SKELDHUB_PLAYERS_CSV") or SRC / "scripts" / "players.csv")
COLORS = ["red", "blue", "green", "pink", "orange", "yellow", "black", "white",
          "purple", "brown", "cyan", "lime", "maroon", "rose", "banana", "gray",
          "tan", "coral"]
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,38}$")


def load_env() -> dict[str, str]:
    env = {}
    p = SRC / ".env"
    if p.exists():
        for line in p.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    env.update({k: v for k, v in os.environ.items() if k in (
        "ADMIN_USER", "ADMIN_PASSWORD", "ADMIN_TOKEN", "SKELDHUB_URL", "ROOT_URL", "HTTP_PORT")})
    return env


ENV = load_env()
BASE = (ENV.get("SKELDHUB_URL") or f"http://127.0.0.1:{ENV.get('HTTP_PORT', '3000')}").rstrip("/")
PUBLIC = (ENV.get("ROOT_URL") or BASE + "/").rstrip("/")
ADMIN = ENV.get("ADMIN_USER", "mira-admin")
ADMIN_PW = ENV.get("ADMIN_PASSWORD", "")
# API token instead of the password (used by the crewreg registration panel)
ADMIN_TOKEN = ENV.get("ADMIN_TOKEN", "")


class ApiError(Exception):
    def __init__(self, code: int, body: str):
        super().__init__(f"HTTP {code}: {body[:300]}")
        self.code = code


class NameTaken(Exception):
    """The user could not be created (name exists or is reserved by Gitea). Nothing to clean up."""


def api(method: str, path: str, data=None, ok=(200, 201, 204), sudo: str | None = None):
    req = urllib.request.Request(BASE + "/api/v1" + path, method=method)
    if ADMIN_TOKEN:
        req.add_header("Authorization", "token " + ADMIN_TOKEN)
    else:
        req.add_header("Authorization", "Basic " + base64.b64encode(f"{ADMIN}:{ADMIN_PW}".encode()).decode())
    if sudo:
        req.add_header("Sudo", sudo)
    if data is not None:
        req.add_header("Content-Type", "application/json")
        req.data = json.dumps(data).encode()
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = r.read().decode()
            return json.loads(body) if body else None
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        if e.code in ok:
            return None
        raise ApiError(e.code, body) from None


def exists(path: str) -> bool:
    try:
        api("GET", path)
        return True
    except ApiError as e:
        if e.code == 404:
            return False
        raise


# ---------- bootstrap ----------

def template_files() -> list[dict]:
    root = SRC / "template-repo"
    files = []
    for f in sorted(root.rglob("*")):
        if f.is_file():
            files.append({"operation": "create", "path": f.relative_to(root).as_posix(),
                          "content": base64.b64encode(f.read_bytes()).decode()})
    return files


def set_org_token_clamp():
    """Org-wide ceiling for GITEA_TOKEN in jobs: read-only everywhere.

    Even if a job is fully compromised, its token can't push a modified workflow.
    Only exposed in the web UI, so we drive the settings form as the admin.
    """

    class _LoopbackPolicy(http.cookiejar.DefaultCookiePolicy):
        def return_ok_secure(self, cookie, request):
            return True

    jar = http.cookiejar.CookieJar(_LoopbackPolicy())
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

#    jar = http.cookiejar.CookieJar()
#    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

    # Gitea 28 has no CSRF tokens anymore (it checks Origin / Sec-Fetch-Site),
    # so a plain form post from a script is fine.
    form = {"user_name": ADMIN, "password": ADMIN_PW}
    opener.open(BASE + "/user/login", urllib.parse.urlencode(form).encode(), timeout=30).read()

    page = BASE + f"/org/{ORG}/settings/actions/general"
    html = opener.open(page, timeout=30).read().decode()
    units = sorted(set(re.findall(r'name="max_unit_access_mode_(\d+)"', html)))
    if not units:
        raise RuntimeError("Actions settings form not found (admin login failed?)")
    form = {"token_permission_mode": "restricted",
            "enable_max_permissions": "on"}
    for u in units:
        form[f"max_unit_access_mode_{u}"] = "read"
    opener.open(page, urllib.parse.urlencode(form).encode(), timeout=30).read()

    html = opener.open(page, timeout=30).read().decode()
    writes = re.findall(r'name="max_unit_access_mode_\d+"[^>]*value="write"[^>]*checked', html)
    if writes:
        raise RuntimeError("token clamp did not apply")
    print(f"  org {ORG}: Actions token = restricted, max read on units {','.join(units)}")


def cmd_bootstrap(_):
    if not exists(f"/orgs/{ORG}"):
        api("POST", "/orgs", {"username": ORG, "full_name": "MIRA HQ", "visibility": "private",
                              "repo_admin_change_team_access": False})
        print(f"  created org {ORG}")
    if not exists(f"/repos/{ORG}/{TEMPLATE}"):
        api("POST", f"/orgs/{ORG}/repos", {"name": TEMPLATE, "private": True, "template": True,
                                          "default_branch": "main", "auto_init": False})
        api("POST", f"/repos/{ORG}/{TEMPLATE}/contents",
            {"branch": "main", "new_branch": "main", "message": "Initial ship systems",
             "files": template_files()})
        print(f"  created template repo {ORG}/{TEMPLATE}")
    api("PATCH", f"/repos/{ORG}/{TEMPLATE}", {"template": True, "has_actions": False})
    set_org_token_clamp()
    set_org_avatar()
    print("bootstrap done")


# ---------- players ----------

def flag() -> str:
    return (SRC / "flag.txt").read_text().strip()


AVATARS = SRC / "scripts" / "avatars"
ORG_AVATAR = SRC / "gitea" / "custom" / "public" / "assets" / "img" / "logo.png"


def set_avatar(name: str):
    """Crewmate avatar in the colour from the player's name (crewmate-<colour>-xxxx)."""
    colors = sorted(p.stem for p in AVATARS.glob("*.png"))
    color = next((part for part in name.split("-") if part in colors), None)
    if color is None:
        color = colors[int.from_bytes(name.encode(), "big") % len(colors)]
    img = base64.b64encode((AVATARS / f"{color}.png").read_bytes()).decode()
    api("POST", "/user/avatar", {"image": img}, sudo=name)


def set_org_avatar():
    api("POST", f"/orgs/{ORG}/avatar", {"image": base64.b64encode(ORG_AVATAR.read_bytes()).decode()})
    print(f"  org {ORG}: avatar set")


def protected(name: str) -> bool:
    """Names whose user or repo must never be created or deleted by player management."""
    return name == ADMIN or REPO_PREFIX + name == TEMPLATE or name == ORG


def add_player(name: str, password: str | None = None) -> tuple[str, str, str]:
    """Create user + repo. On failure, rolls back only what THIS call created, then re-raises.

    Never deletes anything that existed before (another player, the template, the admin).
    """
    if not NAME_RE.match(name):
        raise SystemExit(f"bad player name {name!r}")
    if protected(name):
        raise NameTaken(name)
    password = password or "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(16))
    repo = REPO_PREFIX + name
    created_user = created_repo = False

    try:
        try:
            api("POST", "/admin/users", {
                "username": name, "email": f"{name}@{EMAIL_DOMAIN}", "password": password,
                "must_change_password": False, "send_notify": False,
                "restricted": True, "visibility": "private",
            })
        except ApiError as e:
            # Gitea 28: 409 = user already exists, 422 = name reserved/invalid for Gitea
            if e.code in (409, 422):
                raise NameTaken(name) from None
            raise
        created_user = True
        api("PATCH", f"/admin/users/{name}", {
            "login_name": name, "source_id": 0, "restricted": True, "visibility": "private",
            "max_repo_creation": 0, "allow_create_organization": False,
            "allow_git_hook": False, "allow_import_local": False,
        })
        api("POST", f"/repos/{ORG}/{TEMPLATE}/generate", {
            "owner": ORG, "name": repo, "private": True, "git_content": True,
            "description": f"Ship systems - assigned to {name}",
        })
        created_repo = True  # generate fails if the repo already existed, so this one is ours
        api("PATCH", f"/repos/{ORG}/{repo}", {
            "has_actions": True, "has_issues": True, "has_pull_requests": False,
            "has_wiki": False, "has_projects": False, "has_releases": False, "has_packages": False,
        })
        api("PUT", f"/repos/{ORG}/{repo}/actions/secrets/FLAG", {"data": flag()})
        api("PUT", f"/repos/{ORG}/{repo}/collaborators/{name}", {"permission": "read"})
        set_avatar(name)
    except NameTaken:
        raise
    except Exception:
        # roll back only our own resources; if a step timed out after the server already
        # created something, it is left behind (safe direction: never delete foreign data)
        if created_repo:
            try:
                api("DELETE", f"/repos/{ORG}/{repo}")
            except Exception as e:  # noqa: BLE001
                print(f"rollback: could not delete repo {repo}: {e}", file=sys.stderr)
        if created_user:
            try:
                api("DELETE", f"/admin/users/{name}?purge=true")
            except Exception as e:  # noqa: BLE001
                print(f"rollback: could not delete user {name}: {e}", file=sys.stderr)
        raise
    return name, password, f"{PUBLIC}/{ORG}/{repo}"


def save(rows):
    new = not PLAYERS_CSV.exists()
    with PLAYERS_CSV.open("a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["username", "password", "repo"])
        w.writerows(rows)


def cmd_add_player(a):
    row = add_player(a.name, a.password)
    save([row])
    print(",".join(row))


def cmd_add_random(a):
    rows = []
    for _ in range(a.count):
        name = f"crewmate-{secrets.choice(COLORS)}-{secrets.token_hex(2)}"
        row = add_player(name)
        rows.append(row)
        print(",".join(row))
    save(rows)
    print(f"saved to {PLAYERS_CSV}", file=sys.stderr)


def remove_player(name: str):
    if protected(name):
        raise SystemExit(f"refusing to remove protected name {name!r}")
    repo = REPO_PREFIX + name
    if exists(f"/repos/{ORG}/{repo}"):
        api("DELETE", f"/repos/{ORG}/{repo}")
    if exists(f"/users/{name}"):
        api("DELETE", f"/admin/users/{name}?purge=true")


def cmd_remove_player(a):
    remove_player(a.name)
    print(f"removed {a.name}")


def cmd_reset_password(a):
    """For players who lost the password shown by the registration panel."""
    password = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(16))
    api("PATCH", f"/admin/users/{a.name}", {"login_name": a.name, "source_id": 0, "password": password,
                                            "must_change_password": False})
    print(f"{a.name},{password}")


def cmd_crewreg_token(_):
    """(Re)create the admin API token the registration panel uses and store it in .env."""
    req = urllib.request.Request(BASE + f"/api/v1/users/{ADMIN}/tokens/crewreg", method="DELETE")
    req.add_header("Authorization", "Basic " + base64.b64encode(f"{ADMIN}:{ADMIN_PW}".encode()).decode())
    try:
        urllib.request.urlopen(req, timeout=30).read()
    except urllib.error.HTTPError:
        pass
    req = urllib.request.Request(BASE + f"/api/v1/users/{ADMIN}/tokens", method="POST")
    req.add_header("Authorization", "Basic " + base64.b64encode(f"{ADMIN}:{ADMIN_PW}".encode()).decode())
    req.add_header("Content-Type", "application/json")
    req.data = json.dumps({"name": "crewreg", "scopes": [
        "write:admin", "write:organization", "write:repository", "write:user"]}).encode()
    token = json.loads(urllib.request.urlopen(req, timeout=30).read())["sha1"]
    env = SRC / ".env"
    lines = [l for l in env.read_text().splitlines() if not l.startswith("CREWREG_TOKEN=")]
    lines.append(f"CREWREG_TOKEN={token}")
    env.write_text("\n".join(lines) + "\n")
    print("  crewreg API token written to .env")


def count_players() -> int:
    """Number of player repos (one per player)."""
    return sum(1 for _ in player_repos())


def player_repos():
    page = 1
    while True:
        repos = api("GET", f"/orgs/{ORG}/repos?limit=50&page={page}") or []
        for r in repos:
            if r["name"].startswith(REPO_PREFIX) and r["name"] != TEMPLATE:
                yield r
        if len(repos) < 50:
            return
        page += 1


def cmd_avatars(_):
    set_org_avatar()
    for r in player_repos():
        name = r["name"][len(REPO_PREFIX):]
        set_avatar(name)
        print("avatar", name)


def cmd_list(_):
    for r in player_repos():
        print(r["name"][len(REPO_PREFIX):], r["html_url"])


def cmd_sync_template(_):
    """Push template-repo/ to the template itself (new players) and to every player repo."""
    files = template_files()
    for r in [{"name": TEMPLATE}, *player_repos()]:
        ops = []
        for f in files:
            try:
                cur = api("GET", f"/repos/{ORG}/{r['name']}/contents/{urllib.parse.quote(f['path'])}")
                ops.append({**f, "operation": "update", "sha": cur["sha"]})
            except ApiError as e:
                if e.code != 404:
                    raise
                ops.append(f)
        api("POST", f"/repos/{ORG}/{r['name']}/contents",
            {"branch": "main", "message": "Sync ship systems from template", "files": ops})
        print("synced", r["name"])


def main():
    if not ADMIN_PW and not ADMIN_TOKEN:
        raise SystemExit("ADMIN_PASSWORD missing (src/.env)")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("bootstrap").set_defaults(fn=cmd_bootstrap)
    s = sub.add_parser("add-player")
    s.add_argument("name")
    s.add_argument("-p", "--password")
    s.set_defaults(fn=cmd_add_player)
    s = sub.add_parser("add-random")
    s.add_argument("count", type=int)
    s.set_defaults(fn=cmd_add_random)
    s = sub.add_parser("remove-player")
    s.add_argument("name")
    s.set_defaults(fn=cmd_remove_player)
    sub.add_parser("list").set_defaults(fn=cmd_list)
    sub.add_parser("sync-template").set_defaults(fn=cmd_sync_template)
    sub.add_parser("avatars").set_defaults(fn=cmd_avatars)
    sub.add_parser("crewreg-token").set_defaults(fn=cmd_crewreg_token)
    s = sub.add_parser("reset-password")
    s.add_argument("name")
    s.set_defaults(fn=cmd_reset_password)
    a = p.parse_args()
    try:
        a.fn(a)
    except ApiError as e:
        raise SystemExit(f"API error: {e}")


if __name__ == "__main__":
    main()
