#!/bin/sh
# Organizer check: the code path executed inside the binary must be identical
# for every wrong input (no instruction-count / control-flow oracle), so the
# heap leak is the only per-character side channel.
# Logs every executed translation block under qemu-user and hashes the
# sequence of block addresses that belong to the main executable.
#   ./check_flow.sh [binary]
set -eu
BIN="${1:-$(dirname "$0")/chall}"
LOG=$(mktemp)
IN=$(mktemp)
trap 'rm -f "$LOG" "$IN"' EXIT

seqhash() {
    printf '%s\n' "$1" > "$IN"
    qemu-i386 -d exec,nochain -D "$LOG" "$BIN" < "$IN" > /dev/null || true
    grep -o 'Trace [0-9]*: [0-9a-fx]* \[[0-9a-f/]*\]' "$LOG" \
        | sed -E 's/.*\[[0-9a-f]+\/([0-9a-f]+)\/.*/\1/' \
        | grep -E "^0*8[0-9a-f]{6}$" > "$LOG.seq" || true
    printf '%-44s blocks=%-8s seq=%s\n' "[$1]" "$(wc -l < "$LOG.seq")" \
        "$(md5sum < "$LOG.seq" | cut -c1-16)"
    rm -f "$LOG.seq"
}

seqhash ""
seqhash "AAAA"
seqhash "zeroday{"
seqhash "zeroday{m0v_0nly_bu"
seqhash "zeroday{m0v_0nly_but_th3_h34p_r3m3mb3rX"
echo "(all inputs above must share one seq hash)"
FLAG="$(cat "$(dirname "$0")/flag.txt")"
seqhash "${FLAG}AAAA"
seqhash "$FLAG"
echo "(these two may differ: all FLAG_LEN bytes match, i.e. the end of the leak walk)"
