# Build on Linux (WSL2 is fine). Work files go to $(WORK), which must not be on /mnt/c.
WORK ?= $(HOME)/build/sealed-cargo
export WORK

.PHONY: all clean
all:
	bash ./build.sh all

clean:
	bash ./build.sh clean
	rm -f ../challenge/skeld-storage.qcow2.xz ../release/sealed-cargo.zip
