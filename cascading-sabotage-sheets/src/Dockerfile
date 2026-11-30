FROM python:3.12-slim-bookworm
# binutils assembles the per-instance checker at boot; build.py and server.py need only the stdlib.
RUN apt-get update \
    && apt-get install -y --no-install-recommends binutils \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin crewmate
WORKDIR /app
COPY --chmod=a+rX build.py server.py chall.S flag.txt ./
COPY --chmod=a+rX assets/ ./assets/
COPY --chmod=a+rX vendor/ ./vendor/
USER 10001:10001
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
EXPOSE 8080
CMD ["python3", "server.py"]
