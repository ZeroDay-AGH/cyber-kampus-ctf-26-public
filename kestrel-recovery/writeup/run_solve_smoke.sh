#!/usr/bin/env bash
# Organizer solver smoke harness for Kestrel Recovery.
#
# This does NOT boot an instance: it expects the challenge to be ALREADY
# running (e.g. "sudo docker compose up -d") and drives the solver against
# its UART endpoint, exactly like a participant would.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
BUILD_DIR=${BUILD_DIR:-"$ROOT/build"}
[[ "$BUILD_DIR" = /* ]] || BUILD_DIR="$ROOT/$BUILD_DIR"
UART_HOST=${UART_HOST:-127.0.0.1}
UART_PORT=${UART_PORT:-43211}
mkdir -p "$BUILD_DIR/logs"

if [[ -x "$ROOT/.venv/bin/python" ]]; then
  PYTHON="$ROOT/.venv/bin/python"
elif [[ -x "$ROOT/../.venv/bin/python" ]]; then
  PYTHON="$ROOT/../.venv/bin/python"
else
  PYTHON="${PYTHON:-python3}"
fi

FLIGHT_PAYLOAD="$BUILD_DIR/firmware/flight_test.bin"
[[ -f "$FLIGHT_PAYLOAD" ]] || {
  echo "solve-smoke: missing $FLIGHT_PAYLOAD - run 'make build' first" >&2
  exit 1
}

# NOTE: do not probe the port before running the solver. QEMU's serial
# chardev uses wait=on, so the FIRST client that connects is handed the
# device and any later client sees a dead serial. A probe connection would
# steal it. The solver's own connect error is already clear enough.
if ! PYTHONUNBUFFERED=1 "$PYTHON" "$ROOT/organizer/solve.py" \
  --flight-payload "$FLIGHT_PAYLOAD" --host "$UART_HOST" --port "$UART_PORT"; then
  echo "solve-smoke: solver failed against $UART_HOST:$UART_PORT" >&2
  echo "  If the connection was refused, the instance is not running:" >&2
  echo "    sudo docker compose up -d   # from the challenge directory" >&2
  echo "  If it connected but never reached 'K3DIAG/1 READY', another client" >&2
  echo "  already took the serial device (QEMU wait=on). Restart the" >&2
  echo "  instance and make sure nothing else is connected to it." >&2
  exit 1
fi
