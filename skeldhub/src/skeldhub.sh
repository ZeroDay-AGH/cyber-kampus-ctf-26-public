#!/usr/bin/env bash
# SkeldHub control script. Run from anywhere: ./skeldhub.sh <command>
#
#   setup                 create .env from .env.example with generated secrets
#   start                 build + start everything + one-time setup (idempotent, safe to re-run)
#   stop                  stop (data is kept)
#   restart               stop + start
#   status                containers, URL, number of players
#   logs [service]        follow logs (proxy, crewreg, gitea, runner, jobguard, dind)
#   test                  isolation + registration + pipeline checks (temporary test players)
#   loadtest [N] [secs]   N temporary players open an issue at once, jobs take secs (default 50, 10)
#   players               list players
#   password NAME         new password for a player who lost it
#   remove NAME           delete a player and their repo
#   sync                  push src/template-repo/ to the template and every player repo
#   reset                 DELETE everything (Gitea, players, runner, dind) after confirmation
set -euo pipefail
cd "$(dirname "$0")"

say()  { printf '\033[1;36m[skeldhub]\033[0m %s\n' "$*"; }
die()  { printf '\033[1;31m[skeldhub]\033[0m %s\n' "$*" >&2; exit 1; }
ctl()  { python3 scripts/skeldctl.py "$@"; }
need() { command -v "$1" >/dev/null || die "missing dependency: $1"; }

load_env() {
  [[ -f .env ]] || die "no .env yet: run ./skeldhub.sh setup"
  set -a; source .env; set +a
  [[ -n "${RUNNER_TOKEN:-}" && -n "${ADMIN_PASSWORD:-}" ]] || die ".env: RUNNER_TOKEN / ADMIN_PASSWORD empty (run ./skeldhub.sh setup)"
}

cmd_setup() {
  if [[ -f .env ]]; then say ".env already exists, not touching it"; return; fi
  cp .env.example .env
  rnd() { python3 -c "import secrets; print(secrets.token_hex(24))"; }
  sed -i "s/^RUNNER_TOKEN=$/RUNNER_TOKEN=$(rnd)/; s/^ADMIN_PASSWORD=$/ADMIN_PASSWORD=$(rnd)/" .env
  chmod 600 .env
  say "created .env with fresh secrets. Now set ROOT_URL in .env, then: ./skeldhub.sh start"
}

wait_http() {  # wait_http <url> <what>
  for _ in $(seq 90); do curl -fsS -o /dev/null "$1" 2>/dev/null && return; sleep 2; done
  die "$2 did not come up ($1); see ./skeldhub.sh logs"
}

cmd_start() {
  need docker; need python3; need curl
  [[ -f .env ]] || cmd_setup
  load_env
  [[ "$ROOT_URL" == http://localhost* ]] && say "note: ROOT_URL is still $ROOT_URL (fine locally; set the real URL on the server)"
  say "building and starting containers"
  docker compose up -d --build
  local base="http://127.0.0.1:${HTTP_PORT:-3000}"
  wait_http "$base/api/healthz" "gitea"

  say "admin account"
  if ! docker compose exec -T gitea gitea admin user list --admin | awk '{print $2}' | grep -qx "$ADMIN_USER"; then
    docker compose exec -T gitea gitea admin user create --admin --username "$ADMIN_USER" \
      --password "$ADMIN_PASSWORD" --email "$ADMIN_USER@skeldhub.invalid" --must-change-password=false
  fi
  say "org, template repo, token clamp"
  ctl bootstrap
  say "registration panel"
  ctl crewreg-token
  load_env   # re-read .env: compose prefers shell variables, and the token just changed
  docker compose up -d crewreg
  wait_http "$base/register/healthz" "registration panel"
  curl -fsS "$base/register" -X POST -d "nick=x" | grep -q "not open yet" \
    && die "registration panel has no admin token (see ./skeldhub.sh logs crewreg)"
  cmd_status
  say "ready: ${ROOT_URL}register"
}

cmd_status() {
  docker compose ps --format 'table {{.Service}}\t{{.Status}}'
  if [[ -f .env ]]; then
    load_env
    local n; n=$(ctl list 2>/dev/null | wc -l || true)
    say "URL: $ROOT_URL   players: $n / ${MAX_PLAYERS:-500}"
  fi
}

cleanup_temp_players() {
  if [[ -n "${TEMP_CSV:-}" && -f "$TEMP_CSV" ]]; then
    say "removing temporary players"
    tail -n +2 "$TEMP_CSV" | cut -d, -f1 | while read -r u; do ctl remove-player "$u" >/dev/null || true; done
    rm -f "$TEMP_CSV"
  fi
}

with_temp_players() {  # with_temp_players <N> <command...>: temporary players, always removed afterwards
  local n=$1; shift
  # global on purpose: the EXIT trap runs after this function has returned
  TEMP_CSV=$(mktemp -t skeldhub-players.XXXXXX.csv); rm -f "$TEMP_CSV"
  export SKELDHUB_PLAYERS_CSV="$TEMP_CSV"
  trap cleanup_temp_players EXIT
  say "creating $n temporary players"
  ctl add-random "$n" >/dev/null
  "$@"
}

cmd_test()     { load_env; with_temp_players 2 python3 scripts/selftest.py; }
cmd_loadtest() { load_env; with_temp_players "${1:-50}" python3 scripts/loadtest.py --job-seconds "${2:-10}"; }

cmd_reset() {
  read -r -p "This deletes ALL SkeldHub data (accounts, repos, runs). Type 'reset' to continue: " ans
  [[ "$ans" == "reset" ]] || die "aborted"
  docker compose down -v --remove-orphans
  rm -f scripts/players.csv
  say "everything deleted. Start fresh with: ./skeldhub.sh start"
}

case "${1:-}" in
  setup)    cmd_setup ;;
  start)    cmd_start ;;
  stop)     docker compose down ;;
  restart)  docker compose down; cmd_start ;;
  status)   cmd_status ;;
  logs)     shift; docker compose logs -f --tail 100 "$@" ;;
  test)     cmd_test ;;
  loadtest) shift; cmd_loadtest "$@" ;;
  players)  load_env; ctl list ;;
  password) load_env; [[ -n "${2:-}" ]] || die "usage: $0 password NAME"; ctl reset-password "$2" ;;
  remove)   load_env; [[ -n "${2:-}" ]] || die "usage: $0 remove NAME"; ctl remove-player "$2" ;;
  sync)     load_env; ctl sync-template ;;
  reset)    cmd_reset ;;
  *)        sed -n '2,18p' "$0" | sed 's/^# \{0,1\}//'; exit 1 ;;
esac
