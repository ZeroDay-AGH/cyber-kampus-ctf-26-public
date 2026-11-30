# SIE-1100 (Challenge 3)

## Source layout

- [firmware/](firmware/): guest image build stages and build-layout tests.
- [services/](services/): appliance, serial daemon, and link controller.
- [runtime/](runtime/): Dockerfile, entrypoint, and deployment documentation.
- [builder/](builder/): optional cross-compilation container.
- [organizer/](organizer/README.md): solution, end-to-end checks, and writeup.
- [distribution/participant/](distribution/participant/): participant documentation.
- `build/firmware/`: kernel, rootfs, disk images, and compilation/download caches.
- `build/services/`: compiled native service binaries.
- `build/runtime/`: local runtime staging.
- `dist/`: generated participant packages.

## Common commands

```bash
make build
make run
make runtime-image
make test
make solve-smoke
make dist
make clean
make clean-all
```

`make test` checks layout, shell syntax, and Python services without building
the guest. `make solve-smoke` expects the local appliance to be running;
`make e2e` starts its own snapshot instance.

`make clean` removes final firmware outputs, native service binaries,
runtime staging, and packages, preserving expensive build caches.
`make clean-all` additionally removes the build tree. Both preserve sources
and organizer material.
