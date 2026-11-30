FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends socat \
    && rm -rf /var/lib/apt/lists/*

RUN useradd -m -u 1000 ctf

WORKDIR /app
COPY CMS.py /app/CMS.py
COPY flag.txt /app/archive/flag.txt

RUN chmod 444 /app/archive/flag.txt && chmod 555 /app/CMS.py

USER ctf
EXPOSE 1337

CMD ["socat", "-T", "60", "TCP-LISTEN:1337,reuseaddr,fork", "EXEC:python3 -I /app/CMS.py,stderr"]
