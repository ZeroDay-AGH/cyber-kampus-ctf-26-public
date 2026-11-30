#!/bin/sh
# AERO-03 — szybki start stacji naziemnej.
# Uruchamia groundstation.py z firmwarem chall z tego katalogu.
# Tryb zdalny (instancja organizatora): ./run.sh --remote
set -eu
DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec python3 "$DIR/groundstation.py" --chall "$DIR/chall" "$@"
