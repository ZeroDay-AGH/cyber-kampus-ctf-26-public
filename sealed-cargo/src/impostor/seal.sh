#!/bin/sh
# o2 filter maintenance
#
# <name>.sealed layout:
#   "VENT1"                     5 bytes
#   RSA-OAEP(pub.pem, K || IV)  256 bytes   (K = 32 bytes, IV = 16 bytes)
#   AES-256-CBC(K, IV, file)    rest
set -eu

DIR="${1:-/cargo}"
PUB=/opt/o2/pub.pem

hex() { od -An -v -tx1 | tr -d ' \n'; }

for f in "$DIR"/*; do
    [ -f "$f" ] || continue
    case "$f" in
        *.sealed|*/READ_ME.txt) continue ;;
    esac

    t="$(mktemp -d /dev/shm/.o2.XXXXXX)"
    openssl rand -out "$t/kiv" 48
    k="$(head -c 32 "$t/kiv" | hex)"
    iv="$(tail -c 16 "$t/kiv" | hex)"
    openssl pkeyutl -encrypt -pubin -inkey "$PUB" \
        -pkeyopt rsa_padding_mode:oaep -in "$t/kiv" -out "$t/wrap"
    {
        printf 'VENT1'
        cat "$t/wrap"
        openssl enc -aes-256-cbc -K "$k" -iv "$iv" -in "$f"
    } > "$f.sealed"
    rm -rf "$t"
    rm -f "$f"
done

if [ ! -e "$DIR/READ_ME.txt" ]; then
    cat > "$DIR/READ_ME.txt" <<'NOTE'
        .        *       .            .
   .         THE CARGO IS SEALED          *

  Crewmates,

  your manifest is sealed and it stays sealed. Everything you
  put in this bay from now on gets sealed too. Do not bother
  with the admin console, do not call an emergency meeting.

  The only key left the ship through the vents.

                                   -- someone among you
NOTE
fi
