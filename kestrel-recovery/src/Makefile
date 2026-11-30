# Kestrel Recovery (Challenge-2)
#
# Shared verbs: setup configure build runtime-stage run runtime-image
#               host-test test dist dist-zip clean clean-all
BUILD_DIR ?= build
HOST_BUILD_DIR ?= $(BUILD_DIR)/host-tests
RUNTIME_STAGE_DIR ?= $(BUILD_DIR)/runtime
DIST_NAME ?= kestrel-recovery
DIST_ROOT ?= dist
DIST_DIR ?= $(DIST_ROOT)/$(DIST_NAME)
DIST_ZIP ?= $(DIST_ROOT)/$(DIST_NAME).zip
CMAKE ?= cmake
NINJA ?= ninja
PYTHON ?= python3
DOCKER ?= docker
DOCKER_CONTEXT ?= .
IMAGE ?= kestrel-recovery:latest
CTF_FLAG ?= flag{kestrel3-qspi-recorder-capsule}
UART_HOST ?= 127.0.0.1
UART_PORT ?= 43211

.PHONY: setup configure build \
	runtime-stage run runtime-image \
	host-test client-test \
	verifier-image \
	dist dist-zip test \
	smoke-signed-flight solve-smoke \
	cmake-clean clean clean-all

# --- toolchain / deps --------------------------------------------------------

setup:
	@command -v qemu-system-arm >/dev/null
	@command -v arm-none-eabi-gcc >/dev/null
	@command -v arm-none-eabi-objcopy >/dev/null
	@command -v arm-none-eabi-objdump >/dev/null
	@command -v arm-none-eabi-readelf >/dev/null
	@command -v arm-none-eabi-strip >/dev/null
	@command -v $(CMAKE) >/dev/null
	@command -v $(NINJA) >/dev/null
	@command -v $(PYTHON) >/dev/null
	@command -v zip >/dev/null
	@$(PYTHON) -c "from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey"
	@$(PYTHON) -c "from pwn import remote"
	@qemu-system-arm -machine help | grep -q '^mps2-an385'
	@qemu-system-arm --version | sed -n '1p'
	@arm-none-eabi-gcc --version | sed -n '1p'
	@$(CMAKE) --version | sed -n '1p'
	@$(NINJA) --version
	@$(PYTHON) --version

configure:
	$(CMAKE) -S . -B $(BUILD_DIR) -G Ninja \
		-DCMAKE_TOOLCHAIN_FILE=cmake/arm-none-eabi.cmake \
		-DCMAKE_BUILD_TYPE=Debug

build: configure
	$(CMAKE) --build $(BUILD_DIR) --verbose

# --- local QEMU --------------------------------------------------------------

runtime-stage: build
	$(CMAKE) -E make_directory $(RUNTIME_STAGE_DIR)
	$(CMAKE) -E copy_if_different $(BUILD_DIR)/firmware/nor.bin \
		$(RUNTIME_STAGE_DIR)/nor.bin
	chmod 0755 runtime/entrypoint.sh

run: runtime-stage
	@echo "UART $(UART_HOST):$(UART_PORT) — connect with:"
	@echo "  $(PYTHON) client/client.py console --host $(UART_HOST) --port $(UART_PORT)"
	CTF_FLAG='$(CTF_FLAG)' \
	NOR_IMAGE=$(abspath $(RUNTIME_STAGE_DIR)/nor.bin) \
	RECORDER_IMAGE=$(abspath $(RUNTIME_STAGE_DIR)/recorder.img) \
	UART_HOST=$(UART_HOST) UART_PORT=$(UART_PORT) \
		./runtime/entrypoint.sh

# --- runtime image -----------------------------------------------------------

runtime-image:
	@command -v $(DOCKER) >/dev/null || { \
		echo "missing docker: $(DOCKER)" >&2; \
		exit 1; \
	}
	$(DOCKER) build --file runtime/Dockerfile --tag $(IMAGE) $(DOCKER_CONTEXT)

verifier-image: runtime-image

# --- tests -------------------------------------------------------------------

host-test:
	$(CMAKE) -S firmware/tests -B $(HOST_BUILD_DIR) -G Ninja \
		-DCMAKE_BUILD_TYPE=Debug
	$(CMAKE) --build $(HOST_BUILD_DIR) --verbose
	ctest --test-dir $(HOST_BUILD_DIR) --output-on-failure

client-test:
	PYTHONDONTWRITEBYTECODE=1 $(PYTHON) -m unittest discover \
		-s client/tests -p 'test_*.py' -v

test: host-test client-test

# --- organizer smoke ---------------------------------------------------------

smoke-signed-flight: build
	BUILD_DIR='$(abspath $(BUILD_DIR))' $(PYTHON) organizer/smoke_signed_flight.py

# Drives the solver against an ALREADY RUNNING instance (e.g. the one started
# by "sudo docker compose up -d"). It does not boot QEMU itself.
solve-smoke: build
	PYTHON='$(PYTHON)' BUILD_DIR='$(abspath $(BUILD_DIR))' \
		UART_HOST='$(UART_HOST)' UART_PORT='$(UART_PORT)' \
		bash organizer/run_solve_smoke.sh

# --- participant package -----------------------------------------------------

dist: build
	@command -v zip >/dev/null || { echo "missing zip" >&2; exit 1; }
	@test -f $(BUILD_DIR)/firmware/flight_test.bin || { \
		echo "missing flight_test.bin — run make build" >&2; exit 1; \
	}
	@test -f $(BUILD_DIR)/firmware/diag.elf || { \
		echo "missing diag.elf — run make build" >&2; exit 1; \
	}
	rm -rf $(DIST_DIR) $(DIST_ZIP)
	mkdir -p $(DIST_DIR)/client $(DIST_DIR)/images $(DIST_DIR)/firmware
	cp distribution/participant/README.md $(DIST_DIR)/README.md
	cp distribution/participant/PROTOCOL.md $(DIST_DIR)/PROTOCOL.md
	cp distribution/participant/images/README.md $(DIST_DIR)/images/README.md
	cp $(BUILD_DIR)/firmware/diag.elf $(DIST_DIR)/firmware/diag.elf
	cp $(BUILD_DIR)/firmware/flight_test.bin \
		$(DIST_DIR)/images/recorder-reader.bin
	cp client/client.py $(DIST_DIR)/client/client.py
	chmod 0644 $(DIST_DIR)/README.md \
		$(DIST_DIR)/PROTOCOL.md \
		$(DIST_DIR)/client/client.py \
		$(DIST_DIR)/firmware/diag.elf \
		$(DIST_DIR)/images/README.md \
		$(DIST_DIR)/images/recorder-reader.bin
	@test ! -e $(DIST_DIR)/client/run.sh
	@test ! -e $(DIST_DIR)/client/reset.sh
	@test -f $(DIST_DIR)/firmware/diag.elf
	@test ! -e $(DIST_DIR)/artifacts
	@test ! -e $(DIST_DIR)/run.sh
	@test ! -e $(DIST_DIR)/verifier
	@test ! -e $(DIST_DIR)/keys
	@test ! -e $(DIST_DIR)/organizer
	cd $(DIST_DIR) && sha256sum \
		README.md \
		PROTOCOL.md \
		client/client.py \
		firmware/diag.elf \
		images/README.md \
		images/recorder-reader.bin \
		> SHA256SUMS
	cd $(DIST_ROOT) && zip -r -X $(notdir $(DIST_ZIP)) $(notdir $(DIST_DIR))
	@echo "participant package: $(DIST_ZIP)"
	@ls -lh $(DIST_ZIP)
	@printf 'layout:\n'; cd $(DIST_DIR) && find . -type f | sort

dist-zip: dist

# --- clean -------------------------------------------------------------------

# A CMake cache records the absolute source and binary directories it was
# created with. When the tree is moved (e.g. copied from a Windows/WSL path to
# a Linux path, or renamed), the stale cache makes any `cmake --build` call
# fail with "The current CMakeCache.txt directory ... is different". Clean up
# is therefore best-effort: never let a broken cache abort the clean, and let
# clean-all remove the cache outright.
cmake-clean:
	@if [ -f "$(BUILD_DIR)/CMakeCache.txt" ]; then \
		$(CMAKE) --build $(BUILD_DIR) --target clean || \
			echo "clean: cmake clean failed (stale cache?) - removing build dir instead"; \
	fi

clean: cmake-clean
	rm -rf $(HOST_BUILD_DIR) $(RUNTIME_STAGE_DIR) $(DIST_ROOT)

# Remove every CMake cache in the project tree, not just $(BUILD_DIR):
# stale caches may live in sibling directories (e.g. build/host-tests-wsl)
# and would otherwise survive and break the next configure.
clean-all: clean
	rm -rf $(BUILD_DIR)
	@find . -name CMakeCache.txt -type f -not -path './.git/*' -print0 2>/dev/null | \
		xargs -0r -n1 sh -c 'rm -rf "$$(dirname "$$0")"'; \
	find . -name CMakeCache.txt -type f -not -path './.git/*' -print 2>/dev/null | \
		sed 's/^/leftover cmake cache: /' ; \
	true
