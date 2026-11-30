#!/bin/sh
# AERO-02 — lokalny satelita: QEMU + chall, UART udostepniony przez TCP.
set -eu
UART_PORT=7331
while [ "$#" -gt 0 ]; do
    case "$1" in
        --port)
            if [ "$#" -lt 2 ]; then
                echo 'ERROR: --port wymaga numeru portu.' >&2
                exit 2
            fi
            UART_PORT=$2
            shift 2
            ;;
        -h|--help)
            echo 'Uzycie: ./run.sh [--port PORT]'
            echo 'Uruchamia chall w QEMU. UART nasluchuje na 127.0.0.1:7331 (domyslnie).'
            echo 'W drugim terminalu uruchom: python3 groundstation.py [--port PORT]'
            echo 'Zatrzymanie lokalnego satelity: Ctrl+C w terminalu QEMU.'
            exit 0
            ;;
        *)
            echo 'ERROR: nieznana opcja. Uzycie: ./run.sh [--port PORT]' >&2
            exit 2
            ;;
    esac
done
case "$UART_PORT" in
    ''|*[!0-9]*) echo 'ERROR: port musi byc liczba od 1 do 65535.' >&2; exit 2 ;;
esac
if [ "${#UART_PORT}" -gt 5 ] || [ "$UART_PORT" -lt 1 ] || [ "$UART_PORT" -gt 65535 ]; then
    echo 'ERROR: port musi byc liczba od 1 do 65535.' >&2
    exit 2
fi
DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ ! -f "$DIR/chall" ]; then
    echo 'ERROR: brak firmware chall obok run.sh. Rozpakuj cala paczke zadania.' >&2
    exit 1
fi
if ! command -v qemu-system-arm >/dev/null 2>&1; then
    echo 'ERROR: zainstaluj qemu-system-arm z maszyna mps2-an385.' >&2
    exit 1
fi
printf 'AERO-02: lokalny QEMU, UART TCP 127.0.0.1:%s. Zatrzymanie: Ctrl+C.\n' "$UART_PORT"
printf 'W drugim terminalu: python3 "%s/groundstation.py" --port %s\n' "$DIR" "$UART_PORT"
exec qemu-system-arm -M mps2-an385 -kernel "$DIR/chall" \
    -display none -monitor none \
    -chardev "socket,id=uart0,host=127.0.0.1,port=$UART_PORT,server=on,wait=on" \
    -serial chardev:uart0 -serial null -serial null -serial null -no-reboot
