# Groundstation

Source files live in `services/groundstation/src/`, with checks in `tests/`.
From the challenge root:

```bash
make run
make debug
make groundstation-test
python3 services/groundstation/src/groundstation.py console --host HOST --port 43210
```

`run.sh` owns the QEMU lifetime: `--stop` terminates a running instance and
clears its runtime state.

The console commands are `help`, `status`, `probe`, `raw HEX`, `quit`.
