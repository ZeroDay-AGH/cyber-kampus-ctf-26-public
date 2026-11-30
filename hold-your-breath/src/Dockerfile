FROM ubuntu:24.04

RUN useradd -r -s /usr/sbin/nologin ctf

WORKDIR /app
COPY chall flag.txt ./
RUN chmod 755 chall && chmod 644 flag.txt

USER ctf
EXPOSE 1337
# The binary is its own multi-threaded TCP server: all connections must share one process,
# so no socat fork here. The loop brings it back up if a bad exploit attempt crashes it.
CMD ["sh", "-c", "while :; do /app/chall 1337; sleep 1; done"]
