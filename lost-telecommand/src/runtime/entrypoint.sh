#!/usr/bin/env bash
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/.." && pwd)
PYTHON=${PYTHON:-python3}

# The flag is baked into the image as a static zeroday{...} value (/flag.txt).
# Read it into CTF_FLAG when the environment does not already set one (the
# platform never injects the flag through the environment). A local
# `CTF_FLAG=... make verifier` still wins for development.
if [[ -z "${CTF_FLAG:-}" && -r /flag.txt ]]; then
    CTF_FLAG=$(cat /flag.txt)
    export CTF_FLAG
fi

exec "$PYTHON" "$ROOT/services/uart-proxy/src/__main__.py" "$@"
