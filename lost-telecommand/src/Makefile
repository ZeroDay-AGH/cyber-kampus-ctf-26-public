# Lost Telecommand (Challenge-1)
#
# Shared verbs: setup configure build runtime-stage run runtime-image
#               host-test test dist dist-zip clean clean-all
BUILD_DIR ?= build
HOST_BUILD_DIR ?= $(BUILD_DIR)/host-tests
RUNTIME_STAGE_DIR ?= $(BUILD_DIR)/runtime
DIST_NAME ?= lost-telecommand
DIST_ROOT ?= dist
DIST_DIR ?= $(DIST_ROOT)/$(DIST_NAME)
DIST_ZIP ?= $(DIST_ROOT)/$(DIST_NAME).zip
CMAKE ?= cmake
NINJA ?= ninja
PYTHON ?= python3
DOCKER ?= docker
DOCKER_CONTEXT ?= .
IMAGE ?= lost-telecommand-verifier:latest
CTF_FLAG ?= flag{local-dev}
UART_HOST ?= 127.0.0.1
UART_PORT ?= 43210
.PHONY: setup configure build \
	runtime-stage run debug runtime-image \
	host-test qemu-test groundstation-test common-test \
	runtime-test verifier-test verifier verifier-image \
	dist dist-zip test solve-smoke \
	cmake-clean clean clean-all

# --- toolchain / deps --------------------------------------------------------

setup:
	@command -v qemu-system-arm >/dev/null
	@command -v arm-none-eabi-gcc >/dev/null
	@command -v arm-none-eabi-objcopy >/dev/null
	@command -v arm-none-eabi-objdump >/dev/null
	@command -v arm-none-eabi-readelf >/dev/null
	@command -v arm-none-eabi-strip >/dev/null
	@command -v gdb-multiarch >/dev/null
	@command -v $(CMAKE) >/dev/null
	@command -v $(NINJA) >/dev/null
	@command -v $(PYTHON) >/dev/null
	@command -v zip >/dev/null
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
	$(CMAKE) -E make_directory $(RUNTIME_STAGE_DIR)/firmware
	$(CMAKE) -E copy_if_different services/groundstation/src/run.sh $(RUNTIME_STAGE_DIR)/run.sh
	$(CMAKE) -E copy_if_different services/groundstation/src/groundstation.py \
		$(RUNTIME_STAGE_DIR)/groundstation.py
	$(CMAKE) -E copy_if_different $(BUILD_DIR)/firmware/obc.elf \
		$(RUNTIME_STAGE_DIR)/firmware/obc.elf
	chmod 0755 $(RUNTIME_STAGE_DIR)/run.sh
	chmod 0644 $(RUNTIME_STAGE_DIR)/groundstation.py \
		$(RUNTIME_STAGE_DIR)/firmware/obc.elf

run: runtime-stage
	cd $(RUNTIME_STAGE_DIR) && ./run.sh --uart-port $(UART_PORT)

debug: runtime-stage
	cd $(RUNTIME_STAGE_DIR) && ./run.sh --debug --uart-port $(UART_PORT)

# --- runtime image -----------------------------------------------------------

runtime-image:
	@command -v $(DOCKER) >/dev/null || { \
		echo "missing docker: $(DOCKER)" >&2; \
		exit 1; \
	}
	$(DOCKER) build --file runtime/Dockerfile --tag $(IMAGE) $(DOCKER_CONTEXT)

verifier-image: runtime-image

verifier: build
	CTF_FLAG='$(CTF_FLAG)' \
	FIRMWARE_ELF='$(abspath $(BUILD_DIR)/firmware/obc.organizer.elf)' \
		PYTHON='$(PYTHON)' bash runtime/entrypoint.sh

solve-smoke: build
	$(PYTHON) organizer/solve.py --host $(UART_HOST) --port $(UART_PORT)

# --- tests -------------------------------------------------------------------

host-test:
	$(CMAKE) -S firmware/tests -B $(HOST_BUILD_DIR) -G Ninja \
		-DCMAKE_BUILD_TYPE=Debug
	$(CMAKE) --build $(HOST_BUILD_DIR) --verbose
	ctest --test-dir $(HOST_BUILD_DIR) --output-on-failure

qemu-test: build
	PYTHONDONTWRITEBYTECODE=1 $(PYTHON) firmware/tests/test_qemu.py \
		--organizer $(BUILD_DIR)/firmware/obc.organizer.elf \
		--participant $(BUILD_DIR)/firmware/obc.elf \
		--comparison $(BUILD_DIR)/firmware/obc.no-anti-ai.elf

groundstation-test:
	PYTHONDONTWRITEBYTECODE=1 $(PYTHON) -m unittest discover \
		-s services/groundstation/tests -p 'test_*.py' -v

common-test: runtime-test

runtime-test:
	PYTHONDONTWRITEBYTECODE=1 \
		PYTHONPATH=services/uart-proxy/src \
		$(PYTHON) -m unittest discover -s services/uart-proxy/tests -p 'test_*.py' -v

verifier-test: runtime-test

test: host-test runtime-test groundstation-test

# --- participant package -----------------------------------------------------

dist: build
	@command -v zip >/dev/null || { echo "missing zip" >&2; exit 1; }
	rm -rf $(DIST_DIR) $(DIST_ZIP)
	mkdir -p $(DIST_DIR)/firmware
	cp distribution/participant/README.md $(DIST_DIR)/README.md
	cp services/groundstation/src/run.sh \
		services/groundstation/src/groundstation.py $(DIST_DIR)/
	cp $(BUILD_DIR)/firmware/obc.elf $(DIST_DIR)/firmware/obc.elf
	chmod 0755 $(DIST_DIR)/run.sh
	chmod 0644 $(DIST_DIR)/README.md \
		$(DIST_DIR)/groundstation.py \
		$(DIST_DIR)/firmware/obc.elf
	@arm-none-eabi-readelf -S $(DIST_DIR)/firmware/obc.elf | grep -q ' \.symtab ' \
		&& { echo "dist: firmware/obc.elf still has .symtab (not stripped)" >&2; exit 1; } \
		|| true
	@test ! -e $(DIST_DIR)/firmware/obc.organizer.elf
	@test ! -e $(DIST_DIR)/firmware/obc.no-anti-ai.elf
	@test ! -e $(DIST_DIR)/obc.elf
	@test ! -e $(DIST_DIR)/debug.sh
	@test ! -e $(DIST_DIR)/organizer
	@test ! -e $(DIST_DIR)/groundstation
	cd $(DIST_DIR) && sha256sum \
		README.md \
		firmware/obc.elf \
		run.sh \
		groundstation.py \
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
