FROM docker.io/library/debian:bookworm-slim AS appliance-build

ENV DEBIAN_FRONTEND=noninteractive \
    CROSS=aarch64-linux-gnu- \
    SYSROOT=/opt/sysroot

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        build-essential \
        gcc-aarch64-linux-gnu \
        g++-aarch64-linux-gnu \
        binutils-aarch64-linux-gnu \
        make \
        cmake \
        ninja-build \
        pkg-config \
        bc \
        bison \
        flex \
        perl \
        python3 \
        python3-dev \
        python3-setuptools \
        git \
        ca-certificates \
        curl \
        wget \
        rsync \
        patch \
        file \
        unzip \
        xz-utils \
        bzip2 \
        gzip \
        tar \
        cpio \
        zstd \
        libssl-dev \
        libelf-dev \
        libcap2-bin \
        e2fsprogs \
        fdisk \
        fakeroot \
        dkms \
        util-linux \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir -p "$SYSROOT"

WORKDIR /src
COPY . /src

ARG ALLOW_INSECURE_DOWNLOADS=0
RUN ALLOW_INSECURE_DOWNLOADS="$ALLOW_INSECURE_DOWNLOADS" ./firmware/build.sh

FROM docker.io/library/debian:bookworm-slim

ENV APPLIANCE_IMAGE=/app/appliance.img \
    DEVICE_INITRD=/app/device-initramfs.cpio.gz \
    DEVLINK_PORT=4712 \
    HOSTFWD=tcp::8080-:8080 \
    SHELL_PORT=4444 \
    RUNDIR=/tmp/sie1100 \
    LOGDIR=/tmp/sie1100-logs

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        qemu-system-aarch64 \
        ipxe-qemu \
        e2fsprogs \
        python3 \
        ca-certificates \
        bash \
        coreutils \
        iproute2 \
        mawk \
        findutils \
        grep \
        sed \
        util-linux \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY runtime/entrypoint.sh /app/entrypoint.sh
COPY services/devlink/src/devlink.py /app/devlink.py
COPY --from=appliance-build /src/build/firmware/appliance.img /app/appliance.img
COPY --from=appliance-build /src/build/firmware/device-initramfs.cpio.gz \
    /app/device-initramfs.cpio.gz

# Static flag, baked into the image (zeroday{...}); the entrypoint packs it
# into the sealed activation partition at boot, where the guest installs it
# as the root-only /root/flag.txt. The platform does not inject the flag via
# env. There is exactly one flag.
COPY flag.txt /flag.txt

# Fail the BUILD, not the container, if anything the entrypoint invokes is
# missing. "exited with code 127" at runtime is otherwise a silent,
# restart-looping mystery.
RUN for tool in qemu-system-aarch64 mke2fs debugfs python3 ip awk dd \
             mkdir rm printf sleep kill; do \
        command -v "$tool" >/dev/null || { \
            echo "build: missing required tool: $tool" >&2; exit 1; }; \
    done \
    && chmod 0755 /app/entrypoint.sh \
    && chmod 0444 /flag.txt \
    && useradd --system --uid 10001 --home-dir /app --shell /usr/sbin/nologin challenge \
    && chown -R challenge:challenge /app

USER 10001:10001
EXPOSE 8080 4444

CMD ["/app/entrypoint.sh"]
