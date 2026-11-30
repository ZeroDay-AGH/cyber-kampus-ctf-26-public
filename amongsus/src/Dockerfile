FROM node:20-bookworm-slim

# Chromium + the fonts/libs headless needs. Puppeteer uses the system binary.
RUN apt-get update && apt-get install -y --no-install-recommends \
      chromium fonts-liberation libnss3 libatk-bridge2.0-0 libatk1.0-0 \
      libcups2 libdrm2 libgbm1 libasound2 libpangocairo-1.0-0 libxkbcommon0 \
      libxcomposite1 libxdamage1 libxfixes3 libxrandr2 ca-certificates \
      dumb-init \
 && rm -rf /var/lib/apt/lists/*

ENV PUPPETEER_SKIP_DOWNLOAD=true \
    PUPPETEER_EXECUTABLE_PATH=/usr/bin/chromium \
    NODE_ENV=production \
    PORT=3000 \
    ORIGIN=http://127.0.0.1:3000 \
    BOT_LOOK_MS=6000 \
    BOT_MAX_CONTEXTS=8

WORKDIR /app
COPY app/package.json ./package.json
RUN npm install --omit=dev --no-audit --no-fund
COPY app/ ./
COPY app/flag.txt ./flag.txt

# Clean up the client-served assets at build time (readable source stays in the
# repo). This is a black-box challenge, so the only client code a player sees is
# the deployed copy:
#   - minify the JS (also strips all comments). No --bundle, so the ESM import
#     play.js -> skeld.js stays intact.
#   - strip XML comments from the served SVGs.
RUN npx --yes esbuild@0.23.1 \
      public/home.js public/play.js public/profile.js public/vote.js public/skeld.js \
      --minify --allow-overwrite --outdir=public --log-level=warning \
 && node -e "const fs=require('fs');for(const f of fs.readdirSync('public').filter(x=>x.endsWith('.svg')))fs.writeFileSync('public/'+f,fs.readFileSync('public/'+f,'utf8').replace(/<!--[\s\S]*?-->/g,''))"

# unprivileged user + writable upload dir
RUN useradd -m -u 10001 player \
 && mkdir -p /app/data/uploads \
 && chown -R player:player /app/data
USER player

EXPOSE 3000
ENTRYPOINT ["dumb-init", "--"]
CMD ["node", "server.js"]
