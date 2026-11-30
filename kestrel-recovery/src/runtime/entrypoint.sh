#!/usr/bin/env bash
# Pack the QSPI recorder from CTF_FLAG, then boot NOR under QEMU.
# UART is exposed on TCP; there is no proxy.
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)

NOR_IMAGE=${NOR_IMAGE:-/app/firmware/nor.bin}
RECORDER_IMAGE=${RECORDER_IMAGE:-/tmp/kestrel-recorder.img}
UART_HOST=${UART_HOST:-0.0.0.0}
UART_PORT=${UART_PORT:-43211}
QEMU_BINARY=${QEMU_BINARY:-qemu-system-arm}
MACHINE=${QEMU_MACHINE:-mps2-an385}
QSPI_DEVICE=${QSPI_DEVICE:-m25p80}
QSPI_BUS=${QSPI_BUS:-ssi}
PYTHON=${PYTHON:-python3}

# QEMU's `snapshot=on` overlay for the recorder drive is a temporary file.
# QEMU versions that honour $TMPDIR put it there; point that at the writable
# /tmp (RECORDER_IMAGE lives there too). NOTE: qemu-system-arm 7.2 (Debian
# bookworm, what this image ships) ignores $TMPDIR and always uses /var/tmp, so
# on the read-only hosted rootfs the platform must also mount a writable
# /var/tmp tmpfs (see kona.yaml). This export covers other QEMU builds.
TMPDIR=${TMPDIR:-/tmp}
export TMPDIR

die() { printf 'entrypoint: %s\n' "$*" >&2; exit 1; }

# The flag is baked into the image as a static zeroday{...} value (/flag.txt).
# Read it into CTF_FLAG when the environment does not already set one (the
# platform never injects the flag through the environment); a local
# `CTF_FLAG=... make run` still wins for development.
if [[ -z "${CTF_FLAG:-}" && -r /flag.txt ]]; then
  CTF_FLAG=$(cat /flag.txt)
  export CTF_FLAG
fi

flag_text=${CTF_FLAG:-${FLAG:-}}
[[ -n "$flag_text" ]] || die "CTF_FLAG is required"

packer=${PACK_RECORDER:-}
if [[ -z "$packer" ]]; then
  if [[ -f "$HERE/pack_recorder.py" ]]; then
    packer=$HERE/pack_recorder.py
  elif [[ -f "$HERE/../firmware/tools/pack_recorder.py" ]]; then
    packer=$HERE/../firmware/tools/pack_recorder.py
  else
    die "missing pack_recorder.py"
  fi
fi

[[ -f "$NOR_IMAGE" ]] || die "missing NOR image: $NOR_IMAGE"
command -v "$PYTHON" >/dev/null || die "missing $PYTHON (packs recorder from CTF_FLAG)"
command -v "$QEMU_BINARY" >/dev/null || die "missing $QEMU_BINARY"

"$PYTHON" "$packer" --out "$RECORDER_IMAGE" --flag "$flag_text"

# m25p80 expects a 1 MiB raw image.
rec_size=$(wc -c <"$RECORDER_IMAGE")
[[ "$rec_size" -eq 1048576 ]] || die "recorder.img must be exactly 1 MiB (got ${rec_size})"

major=$("$QEMU_BINARY" --version | sed -n '1s/.*version \([0-9]*\).*/\1/p')
if [[ -z "$major" ]]; then
  die "could not parse QEMU version"
fi

if (( major <= 5 )); then
  serial="tcp:${UART_HOST}:${UART_PORT},server,nodelay"
else
  serial="tcp:${UART_HOST}:${UART_PORT},server=on,wait=on,nodelay=on"
fi

exec "$QEMU_BINARY" \
  -M "$MACHINE" \
  -cpu cortex-m3 \
  -accel tcg \
  -display none \
  -monitor none \
  -nic none \
  -serial "$serial" \
  -drive "file=${RECORDER_IMAGE},if=none,format=raw,id=qspi0,snapshot=on" \
  -device "${QSPI_DEVICE},drive=qspi0,bus=${QSPI_BUS}" \
  -device "loader,file=${NOR_IMAGE},addr=0x00000000,force-raw=on"
