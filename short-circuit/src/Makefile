NAME    = short-circuit
IMAGE   = ubuntu:24.04
CFLAGS  = -O0 -fno-stack-protector -fPIE -pie -fcf-protection=none

# Built inside ubuntu:24.04 (same base as the Dockerfile) so the binary runs on the server's glibc.
chall: chall.c
	docker run --rm -v "$(CURDIR)":/src:Z -w /src $(IMAGE) sh -c '\
		apt-get update -qq && apt-get install -y -qq gcc >/dev/null && \
		gcc $(CFLAGS) -o chall chall.c && chown $(shell id -u):$(shell id -g) chall'

release: chall
	rm -rf ../challenge ../release
	mkdir -p ../challenge ../release
	cp chall chall.c ../challenge/
	cd ../challenge && zip -q ../release/$(NAME).zip chall chall.c

clean:
	rm -f chall

.PHONY: release clean
