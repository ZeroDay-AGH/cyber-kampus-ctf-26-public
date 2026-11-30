FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends socat \
    && rm -rf /var/lib/apt/lists/*

RUN useradd -m -u 1000 ctf

WORKDIR /app
COPY CMS.py /app/CMS.py
# the console runs with /app as its working directory, so players reach the
# flag through the relative path archive/flag.txt
COPY flag.txt /app/archive/flag.txt

# flag is world-readable (the console reads it); source is read/exec only
RUN chmod 444 /app/archive/flag.txt && chmod 555 /app/CMS.py

USER ctf
EXPOSE 1337

# -T 60 kills idle connections after 60s so the box can't be held open forever
CMD ["socat", "-T", "60", "TCP-LISTEN:1337,reuseaddr,fork", "EXEC:python3 -I /app/CMS.py,stderr"]
