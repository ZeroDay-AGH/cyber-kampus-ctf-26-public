FROM node:22-alpine

WORKDIR /app
COPY package.json ./
RUN npm install --omit=dev --no-audit --no-fund

COPY --chmod=a+rX . .
# flag lives outside the web root; the server only serves /app/public
RUN mv flag.txt /flag.txt && chmod 444 /flag.txt \
    && adduser -S -u 10001 crewmate

USER crewmate
ENV PORT=8080 FLAG_FILE=/flag.txt
EXPOSE 8080
CMD ["node", "server.js"]
