# Kestrel Recovery organizer

Organizer-only material:

- [WRITEUP.md](WRITEUP.md): challenge design and solution.
- [solve.py](solve.py): reference solver.
- [run_solve_smoke.sh](run_solve_smoke.sh): solver smoke harness; drives an
  ALREADY RUNNING instance (it does not boot QEMU itself).
- `keys/`: persistent generated signing keys; ignored by Git and Docker.
- [qspi_map.h](qspi_map.h): rescue payload's recorder controller map.
- [Participant brief](../distribution/participant/README.md).

Run commands from the Challenge-2 root:

```bash
make build
make runtime-image
sudo docker compose up -d   # start the instance the smoke test drives
make solve-smoke
```

`make solve-smoke` connects to `UART_HOST:UART_PORT` (default
`127.0.0.1:43211`); override with `make solve-smoke UART_PORT=43221`.

Against a running UART service directly:

```bash
python3 organizer/solve.py --host 127.0.0.1 --port 43211
```

Build helpers live under `firmware/tools/`. `make dist` excludes `organizer/`.
Both cleanup targets preserve `organizer/keys/`: signing identities are
persistent organizer material, not disposable build outputs.
