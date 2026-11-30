# syntax=docker/dockerfile:1
#
# PHP for the Skeld comms console, built from php-src commit
#   31c0ea7d7ff1d1fccb6492e52dab544011628065
# and shipped pre-built. The deploy copies this frozen binary instead of
# recompiling php-src on every sync, so the build is fast and the running
# instance stays byte-identical to the handout. The runtime base image is
# pinned by digest so its libc never drifts.
#
# To rebuild php from source instead of using the frozen binary, enable the
# stage below (slow: clones and compiles php-src on the builder). It also needs
# the one-line sentinel patch, which is withheld from the handout.
#
# ---- rebuild from source (disabled; kept for provenance) ------------------
# FROM debian:bookworm-slim AS phpbuild
# ARG PHP_FIX_COMMIT=31c0ea7d7ff1d1fccb6492e52dab544011628065
# RUN apt-get update && apt-get install -y --no-install-recommends \
#         git ca-certificates build-essential autoconf bison re2c pkg-config \
#     && rm -rf /var/lib/apt/lists/*
# WORKDIR /src
# RUN git clone https://github.com/php/php-src.git . \
#     && git checkout "${PHP_FIX_COMMIT}"
# COPY patches/0001-sentinel.patch /tmp/rearm.patch
# RUN git apply --verbose /tmp/rearm.patch
# RUN ./buildconf --force \
#     && ./configure --prefix=/opt/php --disable-all \
#         --enable-cli --enable-session --enable-filter --enable-ctype \
#         CFLAGS="-O0 -g -fno-pie -fno-stack-protector" LDFLAGS="-no-pie" \
#     && make -j"$(nproc)" && make install
# COPY --from=phpbuild /opt/php /opt/php
# ---------------------------------------------------------------------------

FROM debian:bookworm-slim@sha256:99c0b25c46d0214d5a2091092e7908907dcaecd6a962cde0ac700acee222b6f3
RUN apt-get update && apt-get install -y --no-install-recommends \
        util-linux \
    && rm -rf /var/lib/apt/lists/* \
    && useradd -m -s /usr/sbin/nologin comms

COPY php.bin       /opt/php/bin/php
COPY php/php.ini   /opt/php/lib/php.ini
COPY www/          /app/www/
COPY entrypoint.sh /entrypoint.sh
COPY flag.txt      /flag.txt

RUN chmod 0755 /opt/php/bin/php /entrypoint.sh \
    && chmod 0444 /flag.txt \
    && chown -R comms:comms /app/www
ENV PATH=/opt/php/bin:$PATH

EXPOSE 8080
ENTRYPOINT ["/entrypoint.sh"]
