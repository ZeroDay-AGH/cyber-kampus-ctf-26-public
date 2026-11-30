#!/usr/bin/env bash
set -euo pipefail

die() { printf 'run.sh: %s\n' "$*" >&2; exit 1; }

usage() {
  cat <<'EOF'
Usage: run.sh [options]

  --debug              Halt CPU at reset and expose GDB (default port 1234)
  --gdb-port PORT      GDB listen port (implies --debug; default 1234)
  --uart-port PORT     UART TCP port (default 43210)
  --stop               Stop a running QEMU instance and clear its state
  -h, --help           Show this help

Normal mode starts QEMU and attaches the groundstation console.
Debug mode leaves QEMU halted for gdb-multiarch; stop it with:

  ./run.sh --stop
EOF
}

DEBUG=0
STOP=0
UART_PORT=43210
GDB_PORT=1234

while [[ $# -gt 0 ]]; do
  case "$1" in
    --debug)
      DEBUG=1
      shift
      ;;
    --gdb-port)
      [[ $# -ge 2 ]] || die "--gdb-port requires a value"
      GDB_PORT=$2
      DEBUG=1
      shift 2
      ;;
    --uart-port)
      [[ $# -ge 2 ]] || die "--uart-port requires a value"
      UART_PORT=$2
      shift 2
      ;;
    --stop)
      STOP=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      die "unknown option: $1 (try --help)"
      ;;
  esac
done

[[ "$UART_PORT" =~ ^[0-9]+$ ]] || die "invalid --uart-port"
[[ "$GDB_PORT" =~ ^[0-9]+$ ]] || die "invalid --gdb-port"

# Flat package: script beside firmware/. Nested layout: script one level up.
HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [[ -f "$HERE/firmware/obc.elf" ]]; then
  ROOT=$HERE
elif [[ -f "$HERE/../firmware/obc.elf" ]]; then
  ROOT=$(CDPATH= cd -- "$HERE/.." && pwd)
else
  die "missing firmware/obc.elf"
fi
GS_PY=$HERE/groundstation.py
ELF=$ROOT/firmware/obc.elf
RUNTIME=$ROOT/.runtime
PIDFILE=$RUNTIME/qemu.pid
LOG=$RUNTIME/qemu.log
MACHINE=mps2-an385
qemu_pid=
ready=0

# --stop: terminate the recorded QEMU instance and clear the runtime state.
# This replaces the standalone reset.sh script.
stop_runtime() {
  if [[ ! -f "$PIDFILE" ]]; then
    die "no runtime PID record exists"
  fi
  local pid
  pid=$(<"$PIDFILE")
  [[ "$pid" =~ ^[0-9]+$ ]] || die "invalid runtime PID"

  if kill -0 "$pid" 2>/dev/null; then
    local exe
    exe=$(readlink -f "/proc/$pid/exe" 2>/dev/null || true)
    [[ ${exe##*/} == qemu-system-arm* ]] || die "PID $pid is not qemu-system-arm"
    kill -TERM "$pid" 2>/dev/null || true
    local _
    for _ in $(seq 1 50); do
      kill -0 "$pid" 2>/dev/null || break
      sleep 0.1
    done
    if kill -0 "$pid" 2>/dev/null; then
      kill -KILL "$pid" 2>/dev/null || true
      sleep 0.2
    fi
    kill -0 "$pid" 2>/dev/null && die "QEMU PID $pid still running"
    printf 'Stopped QEMU PID %s\n' "$pid"
  else
    printf 'Cleared stale runtime record for PID %s\n' "$pid"
  fi

  rm -rf -- "$RUNTIME"
}

if (( STOP == 1 )); then
  stop_runtime
  exit 0
fi

port_free() {
  python3 - "$1" <<'PY'
import socket, sys
s = socket.socket()
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
try:
    s.bind(("127.0.0.1", int(sys.argv[1])))
except OSError:
    raise SystemExit(1)
finally:
    s.close()
PY
}

cleanup() {
  local status=$?
  trap - EXIT INT TERM
  if (( DEBUG == 1 )); then
    if (( ready == 0 )) && [[ -n "$qemu_pid" ]]; then
      kill "$qemu_pid" 2>/dev/null || true
      wait "$qemu_pid" 2>/dev/null || true
      rm -rf -- "$RUNTIME"
    fi
  else
    if [[ -n "$qemu_pid" ]]; then
      kill "$qemu_pid" 2>/dev/null || true
      wait "$qemu_pid" 2>/dev/null || true
      rm -rf -- "$RUNTIME"
    fi
  fi
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

[[ -f "$ELF" ]] || die "missing $ELF"
[[ -f "$GS_PY" ]] || die "missing $GS_PY"
command -v qemu-system-arm >/dev/null || die "missing qemu-system-arm"
[[ ! -e "$RUNTIME" ]] || die "runtime already active; stop it first with: $0 --stop"
port_free "$UART_PORT" || die "TCP port $UART_PORT is already occupied"
if (( DEBUG == 1 )); then
  port_free "$GDB_PORT" || die "TCP port $GDB_PORT is already occupied"
else
  command -v python3 >/dev/null || die "missing python3"
fi

major=$(qemu-system-arm --version | sed -n '1s/.*version \([0-9]*\).*/\1/p')
if (( DEBUG == 1 )); then
  if (( major <= 5 )); then
    serial="tcp:127.0.0.1:$UART_PORT,server,nowait,nodelay"
  else
    serial="tcp:127.0.0.1:$UART_PORT,server=on,wait=off,nodelay=on"
  fi
else
  if (( major <= 5 )); then
    serial="tcp:127.0.0.1:$UART_PORT,server,nodelay"
  else
    serial="tcp:127.0.0.1:$UART_PORT,server=on,wait=on,nodelay=on"
  fi
fi

mkdir -- "$RUNTIME"
qemu_args=(
  -M "$MACHINE" -cpu cortex-m3 -accel tcg
  -display none -monitor none
  -serial "$serial"
  -kernel "$ELF"
)
if (( DEBUG == 1 )); then
  qemu_args+=(-S -gdb "tcp:127.0.0.1:$GDB_PORT")
fi

qemu-system-arm "${qemu_args[@]}" >"$LOG" 2>&1 &
qemu_pid=$!
printf '%s\n' "$qemu_pid" >"$PIDFILE"

if (( DEBUG == 1 )); then
  for _ in $(seq 1 100); do
    kill -0 "$qemu_pid" 2>/dev/null || break
    port_free "$GDB_PORT" || { ready=1; break; }
    sleep 0.05
  done
  (( ready == 1 )) || die "QEMU did not expose GDB port $GDB_PORT"

  printf 'Debug QEMU halted (PID %s).\n' "$qemu_pid"
  printf 'UART:       127.0.0.1:%s\n' "$UART_PORT"
  printf 'Terminal 1: python3 %s console\n' "$GS_PY"
  printf 'Terminal 2: gdb-multiarch %s\n' "$ELF"
  printf 'GDB:        set architecture arm\n'
  printf 'GDB:        target remote 127.0.0.1:%s\n' "$GDB_PORT"
  printf 'Stop with:  %s/run.sh --stop\n' "$HERE"
  exit 0
fi

kill -0 "$qemu_pid" 2>/dev/null || die "QEMU exited before console connection"
printf 'QEMU mps2-an385; TCG; UART 127.0.0.1:%s\n' "$UART_PORT"
GROUNDSTATION_BOOT_LINES=2 GROUNDSTATION_QEMU_PID=$qemu_pid \
  python3 "$GS_PY" console
