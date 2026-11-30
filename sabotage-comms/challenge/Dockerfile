# syntax=docker/dockerfile:1
#
# The Skeld comms console: a pre-built, non-PIE php run with ASLR off.
# php was built from php-src commit
#   31c0ea7d7ff1d1fccb6492e52dab544011628065
# The shipped `php.bin` is that exact build; the runtime base image is pinned
# by digest so its libc matches the one in this handout byte-for-byte. Because
# the binary is non-PIE and the entrypoint runs it with ASLR off, every
# code/libc/heap address is constant -- read them once from this handout.
#
#   docker compose up --build        # -> http://localhost:8080
#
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
