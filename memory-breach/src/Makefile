# AERO-03 — Final Orbit — system budowania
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

CFLAGS := -mcpu=cortex-m3 -mthumb -ffreestanding -fno-builtin -fno-common \
         -fno-stack-protector -ffunction-sections -fdata-sections \
         -fno-unwind-tables -fno-asynchronous-unwind-tables \
         -Wall -Wextra -Werror -O1 -g -I$(FW)/include -I$(FW)
LDFLAGS := -nostdlib -T $(FW)/linker.ld -Wl,--gc-sections -Wl,--build-id=none \
           -Wl,-Map,$(BUILD)/chall.map

OBJS := $(BUILD)/chall.o $(BUILD)/startup.o $(BUILD)/uart.o $(BUILD)/uart1.o \
        $(BUILD)/crc32.o $(BUILD)/ltcp.o $(BUILD)/lib.o $(BUILD)/commands.o \
        $(BUILD)/scuttle.o $(BUILD)/config.o \
        $(BUILD)/ed25519/monocypher.o $(BUILD)/ed25519/monocypher-ed25519.o

# wariant TESTOWY (klucz publiczny testowy z dev/crypto; tylko dev)
TESTKEY_CFLAGS := -DAERO_TEST_KEY -I../dev/crypto

.PHONY: all toolchain-check build build-debug run golden test bridge-up \
        bridge-down e2e exploit dist dist-check organizer-package clean

all: build

$(BUILD)/.dir:
	@mkdir -p $(BUILD) $(ART) $(REL)
	@touch $@

$(BUILD)/%.o: $(FW)/%.c | $(BUILD)/.dir
	@mkdir -p $(dir $@)
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD)/%.o: $(FW)/%.S | $(BUILD)/.dir
	$(CC) $(CFLAGS) -c $< -o $@

$(BUILD)/chall.o: chall.c | $(BUILD)/.dir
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
	if command -v $(CROSS)gdb >/dev/null 2>&1; then \
	  echo "arm gdb: $(CROSS)gdb OK"; \
	elif command -v gdb-multiarch >/dev/null 2>&1; then \
	  echo "arm gdb: gdb-multiarch OK"; \
	else \
	  echo "UWAGA: brak arm-none-eabi-gdb/gdb-multiarch — pomiar offsetu GDB niedostepny"; \
	fi; \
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
	@cp $(BUILD)/chall.elf $(ART)/chall.debug.elf
	@cp $(BUILD)/chall.map $(ART)/chall.map
	@$(OBJDUMP) -d $(BUILD)/chall.elf > $(ART)/chall.disasm
	@$(SIZE) $(BUILD)/chall
	@echo "== build OK =="

# wariant TESTOWY firmware (klucz publiczny testowy; artefakt dev-only,
# nigdy w wydaniu ani na serwerze) — do testow pozytywnych kryptografii
$(BUILD)/chall.testkey.elf: $(OBJS:.o=.testkey.o) $(FW)/linker.ld
	$(CC) $(CFLAGS) $(TESTKEY_CFLAGS) $(OBJS:.o=.testkey.o) $(LDFLAGS) \
	    -Wl,-Map,$(BUILD)/chall.testkey.map -o $@

$(BUILD)/%.testkey.o: $(FW)/%.c | $(BUILD)/.dir
	@mkdir -p $(dir $@)
	$(CC) $(CFLAGS) $(TESTKEY_CFLAGS) -c $< -o $@

$(BUILD)/chall.testkey.o: chall.c | $(BUILD)/.dir
	$(CC) $(CFLAGS) $(TESTKEY_CFLAGS) -c $< -o $@

$(BUILD)/startup.testkey.o: $(FW)/startup.S | $(BUILD)/.dir
	$(CC) $(CFLAGS) $(TESTKEY_CFLAGS) -c $< -o $@

$(BUILD)/chall.testkey: $(BUILD)/chall.testkey.elf
	$(STRIP) --strip-debug --strip-unneeded $(BUILD)/chall.testkey.elf -o $@
	@cp $(BUILD)/chall.testkey.elf $(ART)/chall.testkey.elf
	@$(SIZE) $(BUILD)/chall.testkey
	@echo "== build-testkey OK (artefakt dev-only) =="

build-testkey: $(BUILD)/chall.testkey

# narzedzie host: Ed25519 (keypair/sign/check + wektory RFC 8032)
$(BUILD)/ed25519_tool: tools/ed25519_tool.c $(FW)/ed25519/monocypher.c \
                       $(FW)/ed25519/monocypher-ed25519.c | $(BUILD)/.dir
	$(HOSTCC) -O2 -Wall -Wextra -Werror -I$(FW) $^ -o $@

ed25519-tool: $(BUILD)/ed25519_tool
	$(BUILD)/ed25519_tool rfc8032

build-debug: $(BUILD)/chall.elf
	@$(SIZE) $(BUILD)/chall.elf
	@echo "== build-debug OK =="

run: build
	$(PYTHON) groundstation/groundstation.py --chall $(CHAL)/chall

GOLDEN_JSON := $(GV)/golden_vectors.json
GOLDEN_H    := $(GV)/golden_vectors.h

$(GOLDEN_JSON) $(GOLDEN_H): tools/generate_golden_vectors.py
	$(PYTHON) tools/generate_golden_vectors.py

golden: $(GOLDEN_JSON) $(GOLDEN_H)

test: build build-testkey ed25519-tool golden
	@set -e; \
	echo "== test: natywny C (crc32/ltcp vs golden vectors) =="; \
	$(HOSTCC) -O2 -Wall -Wextra -Werror -I$(FW)/include -I$(FW) -I$(GV) \
	    $(TESTS)/test_native_ltcp.c $(FW)/crc32.c $(FW)/ltcp.c \
	    -o $(BUILD)/test_native_ltcp; \
	$(BUILD)/test_native_ltcp; \
	echo "== test: natywny C (macierz handlerow + SCUTTLE) =="; \
	$(HOSTCC) -O2 -Wall -Wextra -Werror -I$(FW)/include -I$(FW) -I$(GV) \
	    $(TESTS)/test_native_commands.c $(FW)/commands.c $(FW)/scuttle.c \
	    $(FW)/config.c $(FW)/crc32.c $(FW)/ltcp.c $(FW)/lib.c \
	    $(FW)/uart.c $(FW)/uart1.c \
    $(FW)/ed25519/monocypher.c $(FW)/ed25519/monocypher-ed25519.c \
    -o $(BUILD)/test_native_commands; \
	$(BUILD)/test_native_commands; \
	echo "== test: natywny C (ASan/UBSan: parser + bezpieczne handlery) =="; \
	$(HOSTCC) -O1 -g -fsanitize=address,undefined -fno-omit-frame-pointer \
	    -Wall -Wextra -Werror -I$(FW)/include -I$(FW) -I$(GV) \
	    $(TESTS)/test_native_asan.c $(FW)/commands.c $(FW)/scuttle.c \
	    $(FW)/config.c $(FW)/crc32.c $(FW)/ltcp.c $(FW)/lib.c \
	    $(FW)/uart.c $(FW)/uart1.c \
    $(FW)/ed25519/monocypher.c $(FW)/ed25519/monocypher-ed25519.c \
    -o $(BUILD)/test_native_asan; \
	ASAN_OPTIONS=detect_leaks=0 $(BUILD)/test_native_asan; \
	echo "== test: natywny C (upload: macierz SAFE + VULN + asercja nadpisania) =="; \
	$(HOSTCC) -O2 -Wall -Wextra -Werror -I$(FW)/include -I$(FW) -I$(GV) \
	    -DAERO_UPLOAD_SAFE $(TESTS)/test_native_upload.c \
	    $(FW)/commands.c $(FW)/scuttle.c $(FW)/config.c $(FW)/crc32.c \
	    $(FW)/ltcp.c $(FW)/lib.c $(FW)/uart.c $(FW)/uart1.c \
	    $(FW)/ed25519/monocypher.c $(FW)/ed25519/monocypher-ed25519.c \
    -o $(BUILD)/test_native_upload_safe; \
	$(BUILD)/test_native_upload_safe matrix; \
	$(HOSTCC) -O2 -Wall -Wextra -Werror -I$(FW)/include -I$(FW) -I$(GV) \
	    $(TESTS)/test_native_upload.c $(FW)/commands.c $(FW)/scuttle.c \
	    $(FW)/config.c $(FW)/crc32.c $(FW)/ltcp.c $(FW)/lib.c \
	    $(FW)/uart.c $(FW)/uart1.c \
    $(FW)/ed25519/monocypher.c $(FW)/ed25519/monocypher-ed25519.c \
    -o $(BUILD)/test_native_upload_vuln; \
	$(BUILD)/test_native_upload_vuln matrix; \
	$(BUILD)/test_native_upload_vuln crash; \
	$(HOSTCC) -O1 -g -fsanitize=address -fno-omit-frame-pointer \
	    -Wall -Wextra -Werror -I$(FW)/include -I$(FW) -I$(GV) \
	    $(TESTS)/test_native_upload.c $(FW)/commands.c $(FW)/scuttle.c \
	    $(FW)/config.c $(FW)/crc32.c $(FW)/ltcp.c $(FW)/lib.c \
	    $(FW)/uart.c $(FW)/uart1.c \
    $(FW)/ed25519/monocypher.c $(FW)/ed25519/monocypher-ed25519.c \
    -o $(BUILD)/test_native_asan_overflow; \
	if ASAN_OPTIONS=detect_leaks=0 \
	    $(BUILD)/test_native_asan_overflow asan-overflow 2>&1 | grep -q 'stack-buffer-overflow'; then \
	  echo "ASan: stack-buffer-overflow wykryty (zamierzona podatnosc) — OK"; \
	else \
	  echo "ASan: BRAK raportu stack-buffer-overflow"; exit 1; \
	fi; \
	echo "== test: Ed25519 (RFC 8032 + krzyzowo + natywny pozytyw + QEMU) =="; \
	$(BUILD)/ed25519_tool rfc8032; \
	$(HOSTCC) -O2 -Wall -Wextra -Werror -I$(FW)/include -I$(FW) $(TESTKEY_CFLAGS) \
	    $(TESTS)/test_native_ed25519.c $(FW)/scuttle.c $(FW)/config.c \
	    $(FW)/crc32.c $(FW)/ltcp.c $(FW)/lib.c $(FW)/uart.c $(FW)/uart1.c \
	    $(FW)/ed25519/monocypher.c $(FW)/ed25519/monocypher-ed25519.c \
	    -o $(BUILD)/test_native_ed25519; \
	$(BUILD)/test_native_ed25519; \
	$(PYTHON) $(TESTS)/test_crypto.py; \
	echo "== test: exploit ret2win lokalnie w QEMU =="; \
	$(PYTHON) $(TESTS)/test_exploit_local.py; \
	echo "== test: python (golden vectors vs specyfikacja) =="; \
	$(PYTHON) $(TESTS)/test_python_ltcp.py; \
	echo "== test: groundstation (lokalnie, --eval, --gdb, audyt) =="; \
	$(PYTHON) $(TESTS)/test_groundstation.py; \
	echo "== test: firmware w QEMU (banner, LTCP/1, odpornosc) =="; \
	$(PYTHON) $(TESTS)/test_bringup.py; \
	$(PYTHON) $(TESTS)/test_firmware_qemu.py; \
	echo "== test: bridge (protokol, flaga, limity) =="; \
	$(PYTHON) $(TESTS)/test_bridge_regressions.py; \
	$(PYTHON) $(TESTS)/test_bridge.py; \
	echo "== test: audyt wydania (11.8) =="; \
	$(PYTHON) $(TESTS)/test_release_audit.py; \
	echo "== test OK =="

bridge-up:
	docker compose -f docker-compose.yaml up -d --build

bridge-down:
	docker compose -f docker-compose.yaml down

e2e: build
	$(PYTHON) $(TESTS)/e2e_runner.py

exploit: build
	$(PYTHON) ../writeup/solve.py --chall $(BUILD)/chall

e2e-remote: build
	$(PYTHON) $(TESTS)/e2e_remote.py

dist: build
	$(PYTHON) tools/build_release.py

dist-check: dist
	$(PYTHON) tools/verify_release.py --e2e

organizer-package: dist-check
	$(PYTHON) tools/make_organizer_package.py

clean:
	rm -rf $(BUILD)
