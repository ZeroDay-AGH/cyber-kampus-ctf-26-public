FROM docker.io/library/debian:bookworm-slim AS firmware-build

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        build-essential \
        cmake \
        ninja-build \
        gcc-arm-none-eabi \
        binutils-arm-none-eabi \
        python3 \
        python3-cryptography \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /src
COPY . /src

RUN cmake -S /src -B /build -G Ninja \
        -DCMAKE_TOOLCHAIN_FILE=/src/cmake/arm-none-eabi.cmake \
        -DCMAKE_BUILD_TYPE=Debug \
    && cmake --build /build --parallel

FROM docker.io/library/debian:bookworm-slim

ENV NOR_IMAGE=/app/firmware/nor.bin \
    RECORDER_IMAGE=/tmp/kestrel-recorder.img \
    UART_HOST=0.0.0.0 \
    UART_PORT=43211

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        python3 \
        qemu-system-arm \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY runtime/entrypoint.sh /app/entrypoint.sh
COPY firmware/tools/pack_recorder.py /app/pack_recorder.py
COPY --from=firmware-build /build/firmware/nor.bin /app/firmware/nor.bin

# Static flag, baked into the image (zeroday{...}); the entrypoint reads it
# into CTF_FLAG and packs it into the QSPI recorder at start. The platform
# does not inject the flag via env.
COPY flag.txt /flag.txt

RUN chmod 0755 /app/entrypoint.sh \
    && chmod 0444 /flag.txt \
    && useradd --system --uid 10001 --home-dir /app --shell /usr/sbin/nologin challenge \
    && chown -R challenge:challenge /app

USER 10001:10001
EXPOSE 43211

CMD ["/app/entrypoint.sh"]
