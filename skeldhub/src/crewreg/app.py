#!/usr/bin/env python3
"""crewreg: self-service registration for SkeldHub.

GET  /register   form: just a nickname
POST /register   creates the player (account + private repo, same as `skeldctl.py add-player`),
                 shows the generated password once, links to the SkeldHub sign-in page.

Talks to Gitea with an admin API token (ADMIN_TOKEN), never with the admin password.
No per-IP limits on purpose (onsite CTF, everyone behind the same wifi); MAX_PLAYERS is a
global safety cap.
"""
import html
import os
import re
import sys
import threading
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, "/app/scripts")
import skeldctl  # noqa: E402

MAX_PLAYERS = int(os.environ.get("MAX_PLAYERS", "500"))
LISTEN_PORT = 8080
# 3-20 chars: lowercase letters, digits, single dashes inside
NICK_RE = re.compile(r"^[a-z0-9](?:[a-z0-9]|-(?=[a-z0-9])){2,19}$")
RESERVED = {
    # Gitea 28 reserved usernames (models/user/user.go) and top-level routes
    "api", "metrics", "v2", "assets", "attachments", "avatar", "avatars", "repo-avatars", "captcha",
    "login", "org", "repo", "user", "explore", "issues", "pulls", "milestones", "notifications",
    "ghost", "gitea-actions", "install", "healthz", "devtest", "admin", "search", "topics", "help",
    "licenses", "dashboard", "settings", "packages", "projects", "wiki", "releases", "raw", "src",
    "commits", "branches", "tags", "compare", "graph", "activity", "actions", "runners", "secrets",
    "webhooks", "keys", "gpg", "rss", "atom", "feeds", "stars", "followers", "following", "orgs",
    "teams", "members", "invite", "oauth2", "openid", "auth", "logout", "signin", "signup",
    "sign-in", "sign-up", "forgot", "reset", "verify", "email", "repos", "users", "static", "public",
    # authority / staff lookalikes
    "administrator", "root", "system", "sysadmin", "superuser", "support", "staff", "moderator",
    "mod", "organizer", "organizers", "organiser", "organisers", "orga", "orgs", "owner", "official",
    "security", "abuse", "postmaster", "hostmaster", "webmaster", "noreply", "no-reply", "mail",
    "info", "contact", "www", "bot", "server", "service",
    # SkeldHub itself
    "mira", "mira-hq", "mirahq", "mira-admin", "skeld", "skeldhub", "skeld-hub", "template",
    "skeld-template", "crewreg", "register", "jobguard", "runner", "dind", "proxy", "gitea",
    "flag", "flags", "ctf", "zeroday", "impostor", "crewmate", "null", "none", "undefined", "test",
}
RESERVED_PREFIXES = ("skeld-", "mira-", "admin", "gitea")
# limits concurrent account creation so a burst doesn't hammer Gitea
WORKERS = threading.BoundedSemaphore(4)
CAP_LOCK = threading.Lock()

PAGE = """<!doctype html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>SkeldHub · Register</title>
<link rel="icon" href="/assets/img/favicon.svg">
<style>
  :root {{ color-scheme: dark; }}
  @font-face {{ font-family: "Varela Round"; src: url("/assets/fonts/VarelaRound-Regular.ttf"); }}
  body {{ margin: 0; min-height: 100vh; display: flex; align-items: center; justify-content: center;
         background: #16181d; color: #dfe3ea; font: 15px/1.5 -apple-system, "Segoe UI", system-ui, sans-serif;
         background-image: radial-gradient(1px 1px at 20px 30px, #ffffffaa 50%, transparent 51%),
           radial-gradient(1px 1px at 140px 80px, #ffffff77 50%, transparent 51%),
           radial-gradient(1.5px 1.5px at 90px 160px, #9fd6e899 50%, transparent 51%),
           radial-gradient(1.5px 1.5px at 260px 40px, #f5d54766 50%, transparent 51%);
         background-size: 300px 260px; }}
  .card {{ width: min(420px, calc(100vw - 32px)); background: #13161c; border: 1px solid #2e333e;
          border-radius: 10px; padding: 28px 28px 24px; box-sizing: border-box; text-align: center; }}
  .card img {{ width: 88px; height: 88px; }}
  h1 {{ font-family: "Varela Round", sans-serif; font-weight: 600; margin: 10px 0 18px; font-size: 28px; color: #fff; }}
  h1 span {{ color: #38c9d8; }}
  form {{ display: flex; flex-direction: column; gap: 12px; text-align: left; }}
  label {{ font-size: 13px; color: #a9b5cc; }}
  input {{ background: #14171d; border: 1px solid #313642; border-radius: 6px; color: #fff;
          padding: 10px 12px; font: inherit; }}
  input:focus {{ outline: none; border-color: #38c9d8; }}
  .hint {{ font-size: 12px; color: #7684a0; margin-top: -6px; }}
  .btn {{ display: inline-block; background: #38c9d8; color: #0b1014; border: 0; border-radius: 6px;
         padding: 10px 14px; font: 600 15px/1.2 inherit; cursor: pointer; text-decoration: none; text-align: center; }}
  .btn:hover {{ background: #4ccedc; }}
  .err {{ background: #3a1519; border: 1px solid #d42f3c; color: #ffd6da; border-radius: 6px;
         padding: 8px 12px; font-size: 14px; text-align: left; }}
  .cred {{ background: #0f1216; border: 1px solid #313642; border-radius: 6px; padding: 12px;
          text-align: left; margin: 0 0 14px; }}
  .cred div {{ display: flex; justify-content: space-between; gap: 10px; align-items: center; }}
  .cred code {{ font: 15px ui-monospace, SFMono-Regular, Menlo, monospace; color: #fff; word-break: break-all; }}
  .cred small {{ color: #7684a0; }}
  .copy {{ background: #222730; color: #dfe3ea; border: 1px solid #313642; border-radius: 6px;
          padding: 4px 8px; font-size: 12px; cursor: pointer; }}
  .warn {{ color: #f5d547; font-size: 13px; margin: 0 0 16px; }}
</style></head>
<body><main class="card">
<img src="/assets/img/logo.svg" alt="">
<h1>Skeld<span>Hub</span></h1>
{content}
</main></body></html>
"""

FORM = """{error}
<form method="post" action="/register" autocomplete="off">
  <label for="nick">Nickname</label>
  <input id="nick" name="nick" value="{nick}" required minlength="3" maxlength="20"
         pattern="[a-z0-9](?:[a-z0-9]|-(?=[a-z0-9])){{2,19}}" autofocus>
  <div class="hint">3–20 characters: lowercase letters, digits and single dashes.</div>
  <button class="btn" type="submit">Create account</button>
</form>
"""

DONE = """<div class="cred">
  <div><small>Username</small></div>
  <div><code id="u">{nick}</code></div>
  <div style="margin-top:10px"><small>Password</small>
    <button class="copy" type="button" onclick="navigator.clipboard.writeText(document.getElementById('p').textContent);this.textContent='Copied'">Copy</button></div>
  <div><code id="p">{password}</code></div>
</div>
<p class="warn">Save your password now: it is shown only once.</p>
<a class="btn" href="/user/login">Go to SkeldHub</a>
"""


def form_page(error="", nick=""):
    err = f'<div class="err">{html.escape(error)}</div>' if error else ""
    return PAGE.format(content=FORM.format(error=err, nick=html.escape(nick)))


def register(nick):
    """Returns (password, error)."""
    if not skeldctl.ADMIN_TOKEN:
        return None, "Registration is not open yet."
    if not NICK_RE.match(nick):
        return None, "Use 3–20 characters: lowercase letters, digits and single dashes."
    if nick in RESERVED or nick.startswith(RESERVED_PREFIXES):
        return None, "This nickname is not available."
    with WORKERS:
        with CAP_LOCK:
            if skeldctl.count_players() >= MAX_PLAYERS:
                return None, "Registration is closed: the ship is full. Ask the organisers."
        try:
            # add_player rolls back only what it created itself on failure
            _, password, _ = skeldctl.add_player(nick)
        except skeldctl.NameTaken:
            return None, "This nickname is already taken."
        except BaseException:  # incl. SystemExit from skeldctl: never kill the server thread
            traceback.print_exc()
            return None, "Something went wrong, please try again."
    print(f"[crewreg] registered {nick}", flush=True)
    return password, None


class Handler(BaseHTTPRequestHandler):
    server_version = "crewreg"
    sys_version = ""
    timeout = 15  # per-connection socket timeout: slow clients can't pin threads forever

    def send_page(self, body, status=200):
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; img-src 'self'; font-src 'self'; style-src 'unsafe-inline'; "
                         "script-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        if path == "/register/healthz":
            return self.send_page("ok")
        if path in ("/register", "/register/"):
            return self.send_page(form_page())
        self.send_page("not found", 404)

    def do_POST(self):
        if urllib.parse.urlsplit(self.path).path not in ("/register", "/register/"):
            return self.send_page("not found", 404)
        try:
            length = max(0, min(int(self.headers.get("Content-Length", "0")), 1024))
        except ValueError:
            length = 0
        fields = urllib.parse.parse_qs(self.rfile.read(length).decode(errors="replace"))
        nick = (fields.get("nick", [""])[0]).strip().lower()
        password, error = register(nick)
        if error:
            return self.send_page(form_page(error, nick), 400)
        self.send_page(PAGE.format(content=DONE.format(nick=html.escape(nick), password=html.escape(password))))

    def log_message(self, fmt, *args):  # no request logging (no passwords anywhere in logs)
        pass


def main():
    if not skeldctl.ADMIN_TOKEN:
        print("[crewreg] ADMIN_TOKEN missing (run ./skeldhub.sh start): registration stays closed", flush=True)
    print(f"[crewreg] listening on :{LISTEN_PORT}, max players {MAX_PLAYERS}", flush=True)
    server = ThreadingHTTPServer(("0.0.0.0", LISTEN_PORT), Handler)
    server.daemon_threads = True
    server.serve_forever()


if __name__ == "__main__":
    main()
