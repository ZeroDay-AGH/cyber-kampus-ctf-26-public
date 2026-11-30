NAME    = hold-your-breath
IMAGE   = ubuntu:24.04
CFLAGS  = -O0 -fstack-protector-strong -fPIE -pie -Wl,-z,relro,-z,now -fcf-protection=none -pthread

# Built inside ubuntu:24.04 (same base as the Dockerfile) so the binary runs on the server's glibc.
chall: chall.c
# libc/ld are copied before apt-get: installing gcc may upgrade libc6, and players need the exact
# libc of the runtime image.
	docker run --rm -v "$(CURDIR)":/src:Z -w /src $(IMAGE) sh -c '\
		cp -L /lib/x86_64-linux-gnu/libc.so.6 /lib64/ld-linux-x86-64.so.2 . && \
		apt-get update -qq && apt-get install -y -qq gcc >/dev/null && \
		gcc $(CFLAGS) -o chall chall.c && \
		chown $(shell id -u):$(shell id -g) chall libc.so.6 ld-linux-x86-64.so.2'

release: chall
	rm -rf ../challenge ../release
	mkdir -p ../challenge ../release
	cp chall chall.c libc.so.6 ld-linux-x86-64.so.2 ../challenge/
	cd ../challenge && zip -q ../release/$(NAME).zip chall chall.c libc.so.6 ld-linux-x86-64.so.2

clean:
	rm -f chall libc.so.6 ld-linux-x86-64.so.2

.PHONY: release clean
