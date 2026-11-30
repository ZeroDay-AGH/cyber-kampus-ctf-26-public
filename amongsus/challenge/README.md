# Deployable

The live instance is built and run from `../src`:

    cd ../src
    docker compose up -d --build     # http://127.0.0.1:3000

`src/app/flag.txt` (or the `FLAG` env var in docker-compose.yaml) holds the real
flag. This is a **black-box** challenge: players receive only a URL to the running
instance — no source handout. The client JS served from `/static` is minified
during the image build (see `src/Dockerfile`).
