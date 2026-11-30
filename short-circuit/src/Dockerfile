FROM ubuntu:24.04

RUN apt-get update \
 && apt-get install -y --no-install-recommends socat \
 && rm -rf /var/lib/apt/lists/* \
 && useradd -r -s /usr/sbin/nologin ctf

WORKDIR /app
COPY chall flag.txt ./
RUN chmod 755 chall && chmod 644 flag.txt

USER ctf
EXPOSE 1337
CMD ["socat", "TCP-LISTEN:1337,reuseaddr,fork", "EXEC:/app/chall,stderr"]
