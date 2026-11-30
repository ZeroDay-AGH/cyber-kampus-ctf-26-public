# Lost Telecommand organizer

Organizer-only material:

- [WRITEUP.md](WRITEUP.md): challenge design and solution.
- [solve.py](solve.py): reference solver.
- [Participant brief](../distribution/participant/README.md).

Run commands from the Challenge-1 root:

```bash
make build
make runtime-image
make verifier
```

In another terminal:

```bash
python3 organizer/solve.py --host 127.0.0.1 --port 43210
```

The local participant workflow remains `make run` and `make debug`
(stop a debug instance with `build/runtime/run.sh --stop`). `make dist`
packages participant files only; it excludes
`organizer/`. This challenge has no organizer signing keys.
