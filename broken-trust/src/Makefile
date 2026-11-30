# AERO-02 — Broken Trust — system budowania
#
# Wszystkie cele uruchamiane z katalogu zadania: make -C src <cel>
# Zadanie jest samodzielne: nie odnosi sie do katalogow innych zadan.

CROSS   ?= arm-none-eabi-
CC      := $(CROSS)gcc
OBJDUMP := $(CROSS)objdump
STRIP   := $(CROSS)strip
SIZE    := $(CROSS)size
HOSTCC  ?= gcc
PYTHON  ?= python3
QEMU    ?= qemu-system-arm

FW     := firmware
BUILD  := build
ART    := ../dev/artifacts
TESTS  := ../dev/tests
GV     := ../dev/golden-vectors
CHAL   := ../challenge
REL    := ../release

CFLAGS := -std=c11 -mcpu=cortex-m3 -mthumb -ffreestanding -fno-builtin -fno-common \
         -fno-stack-protector -ffunction-sections -fdata-sections \
         -fno-unwind-tables -fno-asynchronous-unwind-tables \
         -Wall -Wextra -Werror -O1 -g -I$(FW)/include
LDFLAGS := -nostdlib -T $(FW)/linker.ld -Wl,--gc-sections -Wl,--build-id=none \
           -Wl,-Map,$(BUILD)/chall.map

OBJS := $(BUILD)/chall.o $(BUILD)/startup.o $(BUILD)/uart.o \
        $(BUILD)/crc32.o $(BUILD)/ltcp.o $(BUILD)/lib.o $(BUILD)/session.o \
        $(BUILD)/commands.o $(BUILD)/archive.o

.PHONY: all toolchain-check build build-debug run golden test bridge-up \
        bridge-down e2e e2e-remote dist dist-check organizer-package clean \
        test-native test-python test-qemu test-bridge test-sanitize \
        test-docker standalone-check

all: build

$(BUILD)/.dir:
	@mkdir -p $(BUILD) $(ART) $(REL)
	@touch $@

$(BUILD)/%.o: $(FW)/%.c $(wildcard $(FW)/include/*.h) | $(BUILD)/.dir
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD)/%.o: $(FW)/%.S | $(BUILD)/.dir
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD)/chall.o: chall.c $(wildcard $(FW)/include/*.h) | $(BUILD)/.dir
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD)/chall.elf: $(OBJS) $(FW)/linker.ld
	$(CC) $(CFLAGS) $(OBJS) $(LDFLAGS) -o $@

toolchain-check:
	@set -e; \
	for t in $(CROSS)gcc $(CROSS)objdump $(CROSS)strip $(CROSS)size $(QEMU) $(PYTHON) make $(HOSTCC); do \
	  command -v $$t >/dev/null 2>&1 || { echo "BRAK NARZEDZIA: $$t"; exit 1; }; \
	done; \
	$(QEMU) -M help 2>/dev/null | grep -q 'mps2-an385' || { echo "QEMU bez maszyny mps2-an385"; exit 1; }; \
	$(PYTHON) -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)' || { echo "python < 3.10"; exit 1; }; \
	if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then \
	  echo "docker compose: OK"; \
	else \
	  echo "UWAGA: docker compose niedostepny — e2e-remote wymaga lokalnego bridge'a"; \
	fi; \
	echo "== toolchain OK =="

build: $(BUILD)/chall.elf
	$(STRIP) --strip-debug --strip-unneeded $(BUILD)/chall.elf -o $(BUILD)/chall
	@mkdir -p $(CHAL)
	@cp $(BUILD)/chall chall
	@cp $(BUILD)/chall $(CHAL)/chall
	@cp groundstation/groundstation.py groundstation/run.sh $(CHAL)/
	@chmod +x $(CHAL)/run.sh
	@cp $(BUILD)/chall.elf $(ART)/chall.debug.elf
	@cp $(BUILD)/chall.map $(ART)/chall.map
	@$(OBJDUMP) -d $(BUILD)/chall.elf > $(ART)/chall.disasm
	@$(SIZE) $(BUILD)/chall
	@echo "== build OK =="

build-debug: $(BUILD)/chall.elf
	@$(SIZE) $(BUILD)/chall.elf
	@echo "== build-debug OK =="

run: build
	$(CHAL)/run.sh

GOLDEN_JSON := $(GV)/golden_vectors.json
GOLDEN_H    := $(GV)/golden_vectors.h

$(GOLDEN_JSON) $(GOLDEN_H): tools/generate_golden_vectors.py
	$(PYTHON) tools/generate_golden_vectors.py

golden: $(GOLDEN_JSON) $(GOLDEN_H)

test: build golden test-native test-python test-sanitize test-qemu test-bridge

test-native: golden | $(BUILD)/.dir
	$(HOSTCC) -O2 -Wall -Wextra -Werror -I$(FW)/include -I$(GV) \
	    $(TESTS)/test_native_ltcp.c $(FW)/crc32.c $(FW)/ltcp.c -o $(BUILD)/test_native_ltcp
	$(BUILD)/test_native_ltcp
	$(HOSTCC) -O2 -Wall -Wextra -Werror -I$(FW)/include \
	    $(TESTS)/test_native_session.c $(FW)/session.c -o $(BUILD)/test_native_session
	$(BUILD)/test_native_session
	$(HOSTCC) -O2 -Wall -Wextra -Werror -I$(FW)/include \
	    $(TESTS)/test_native_matrix.c $(FW)/commands.c $(FW)/session.c \
	    $(FW)/archive.c -o $(BUILD)/test_native_matrix
	$(BUILD)/test_native_matrix

test-python: golden
	$(PYTHON) $(TESTS)/test_python_ltcp.py
	$(PYTHON) $(TESTS)/test_groundstation_audit.py

test-qemu: build
	$(PYTHON) $(TESTS)/test_firmware_qemu.py
	$(PYTHON) $(TESTS)/test_golden_qemu.py
	$(PYTHON) $(TESTS)/test_groundstation_shell.py

test-bridge: build
	$(PYTHON) $(TESTS)/test_bridge.py
	$(PYTHON) $(TESTS)/test_bridge_limits.py
	$(PYTHON) $(TESTS)/test_golden_bridge.py

test-sanitize: | $(BUILD)/.dir
	$(HOSTCC) -O1 -g -Wall -Wextra -Werror -fsanitize=address,undefined \
	    -fno-omit-frame-pointer -I$(FW)/include -I$(GV) \
	    $(TESTS)/test_native_ltcp.c $(FW)/ltcp.c $(FW)/crc32.c -o $(BUILD)/test_ltcp_sanitize
	ASAN_OPTIONS=detect_leaks=0 UBSAN_OPTIONS=halt_on_error=1 $(BUILD)/test_ltcp_sanitize
	$(HOSTCC) -O1 -g -Wall -Wextra -Werror -fsanitize=address,undefined \
	    -fno-omit-frame-pointer -I$(FW)/include $(TESTS)/test_native_session.c \
	    $(FW)/session.c -o $(BUILD)/test_session_sanitize
	ASAN_OPTIONS=detect_leaks=0 UBSAN_OPTIONS=halt_on_error=1 $(BUILD)/test_session_sanitize
	$(HOSTCC) -O1 -g -Wall -Wextra -Werror -fsanitize=address,undefined \
	    -fno-omit-frame-pointer -I$(FW)/include $(TESTS)/test_native_handlers.c \
	    $(FW)/ltcp.c $(FW)/crc32.c $(FW)/commands.c $(FW)/session.c $(FW)/archive.c \
	    -o $(BUILD)/test_handlers_sanitize
	ASAN_OPTIONS=detect_leaks=0 UBSAN_OPTIONS=halt_on_error=1 $(BUILD)/test_handlers_sanitize

bridge-up: build
	docker compose -f docker-compose.yaml up -d --build

bridge-down:
	docker compose -f docker-compose.yaml down

e2e: build
	$(PYTHON) $(TESTS)/e2e_runner.py

e2e-remote: build
	$(PYTHON) $(TESTS)/e2e_remote.py

dist: build
	$(PYTHON) tools/build_release.py

dist-check: dist
	$(PYTHON) tools/verify_release.py

organizer-package: test dist-check
	$(PYTHON) tools/make_organizer_package.py

test-docker: build
	$(PYTHON) $(TESTS)/test_docker.py

standalone-check:
	$(PYTHON) $(TESTS)/check_standalone.py

clean:
	rm -rf $(BUILD)
