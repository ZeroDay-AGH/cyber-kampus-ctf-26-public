# Inner Docker daemon for Actions jobs, with gVisor as its (only used) runtime.
# Keeps job containers, volumes and networks off the host Docker entirely.

# gVisor, pinned + checksummed
FROM alpine:3.24.3 AS gvisor
ARG GVISOR_RELEASE=20261019.0
ARG GVISOR_SHA512=7cbc2aeeee809dcccfb40e612504a1b76f2c119790cee59e482f7b35428cccc4f71705e7e322442d07d1f7d29b5d9e72e31319fc3088d6dcbec9fc7c1f0d8881
RUN apk add --no-cache curl bzip2 tar \
 && curl -fsSL "https://storage.googleapis.com/gvisor/releases/release/${GVISOR_RELEASE}/x86_64/gvisor.tar.bz2" -o /gvisor.tar.bz2 \
 && echo "${GVISOR_SHA512}  /gvisor.tar.bz2" | sha512sum -c - \
 && mkdir /out && tar -xjf /gvisor.tar.bz2 -C /out

# Root filesystem of the image every job runs in (imported as skeld-job:1 at startup).
# Only `run:` steps are supported: no Node, so JS actions (actions/checkout etc.) don't work.
FROM alpine:3.24.3 AS job
RUN apk add --no-cache bash git curl jq ca-certificates coreutils

FROM docker:29.9.2-dind
# mkfs.xfs for the size-capped docker data disk (see entrypoint.sh)
RUN apk add --no-cache xfsprogs
COPY --from=gvisor /out/runsc /out/containerd-shim-runsc-v1 /usr/local/bin/
COPY --from=gvisor /out/gvisor-bin /usr/local/bin/gvisor-bin
COPY --from=job / /opt/skeld-job-rootfs
COPY daemon.json /etc/docker/daemon.json
COPY --chmod=0755 entrypoint.sh /usr/local/bin/skeld-dind
ENV DOCKER_HOST=unix:///run/dind/docker.sock
ENTRYPOINT ["/usr/local/bin/skeld-dind"]
