FROM docker.io/library/debian:bookworm-slim AS firmware-build

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        cmake \
        ninja-build \
        gcc-arm-none-eabi \
        binutils-arm-none-eabi \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /src
COPY . /src

RUN cmake -S /src -B /build -G Ninja \
        -DCMAKE_TOOLCHAIN_FILE=/src/cmake/arm-none-eabi.cmake \
        -DCMAKE_BUILD_TYPE=Debug \
    && cmake --build /build --parallel

FROM docker.io/library/debian:bookworm-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FIRMWARE_ELF=/app/firmware/obc.organizer.elf \
    LISTEN_HOST=0.0.0.0 \
    LISTEN_PORT=43210 \
    HEALTH_HOST=0.0.0.0 \
    HEALTH_PORT=8080 \
    MAX_SESSIONS=4

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        python3 \
        qemu-system-arm \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY runtime/entrypoint.sh /app/runtime/entrypoint.sh
COPY services/uart-proxy/src/ /app/services/uart-proxy/src/
COPY --from=firmware-build /build/firmware/obc.organizer.elf \
    /app/firmware/obc.organizer.elf

# Static flag, baked into the image (zeroday{...}); the entrypoint reads it
# into CTF_FLAG at start. The platform does not inject the flag via env.
COPY flag.txt /flag.txt

RUN chmod 0755 /app/runtime/entrypoint.sh \
    && chmod 0444 /flag.txt \
    && useradd --system --uid 10001 --home-dir /app --shell /usr/sbin/nologin verifier \
    && chown -R verifier:verifier /app

USER 10001:10001
EXPOSE 43210 8080

CMD ["/app/runtime/entrypoint.sh"]
