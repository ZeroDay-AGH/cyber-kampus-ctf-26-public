FROM python:3.12-slim
RUN apt-get update \
    && apt-get install -y --no-install-recommends qemu-system-arm \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY bridge/ /app/bridge/
COPY chall /app/firmware/chall
# Static flag, baked into the image (zeroday{...}); the bridge reads it
# at start via FLAG_FILE. The platform injects no flag and mounts no secret,
# so the baked path is the default. A local `docker compose up` still
# bind-mounts src/flag.txt onto /run/secrets/flag and sets FLAG_FILE to it.
COPY flag.txt /app/flag.txt
USER 1000:1000
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    FLAG_FILE=/app/flag.txt FIRMWARE=/app/firmware/chall
EXPOSE 7332
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD python -c "import socket; s=socket.create_connection(('127.0.0.1',7332),2); assert b'BRIDGE' in s.recv(1024); s.close()"
CMD ["python", "-m", "bridge.app.main"]
