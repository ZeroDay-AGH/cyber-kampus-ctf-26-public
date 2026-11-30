# AERO-03 — obraz bridge'a (organizator).
# Build context: src/ (chall zbudowany wczesniej przez make -C src build).
FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends qemu-system-arm \
    && rm -rf /var/lib/apt/lists/*

# uzytkownik non-root (uid 1000)
RUN useradd --uid 1000 --create-home bridge

COPY bridge/ /app/bridge/
COPY chall /app/firmware/chall
# Static flag, baked into the image (zeroday{...}); the bridge reads it
# at start via FLAG_FILE. The platform injects no flag and mounts no secret,
# so the baked path is the default. A local `docker compose up` still
# bind-mounts src/flag.txt onto /run/secrets/flag and sets FLAG_FILE to it.
COPY flag.txt /app/flag.txt

USER bridge
WORKDIR /app

ENV FLAG_FILE=/app/flag.txt
EXPOSE 7333

# probe TCP z oczekiwaniem bannera na lokalnym porcie bridge'a
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python3 -c "import socket; s=socket.create_connection(('127.0.0.1',7333),5); b=s.recv(64); s.close(); exit(0 if b'AERO-CORE-03 BRIDGE' in b else 1)"

CMD ["python3", "-m", "bridge.app.main"]
