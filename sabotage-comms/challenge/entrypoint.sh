#!/bin/bash
set -u

# Flag lives outside the docroot; the console never serves it.
if [ ! -s /flag.txt ]; then
    printf '%s\n' "${FLAG:-zeroday{local_test_flag_do_not_submit}}" > /flag.txt
fi
chown root:root /flag.txt
chmod 0444 /flag.txt
unset FLAG

cd /app/www
while true; do
  setpriv --reuid=comms --regid=comms --init-groups \
      setarch "$(uname -m)" -R \
      /opt/php/bin/php -c /opt/php/lib/php.ini \
          -S 0.0.0.0:8080 -t /app/www </dev/null || true
  echo "[supervisor] comms console restarting..." >&2
  sleep 1
done
