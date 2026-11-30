# AmongSus challenge build helpers
CHALL  := amongsus

.PHONY: build up down logs clean

# Black-box challenge: no source handout. The client JS served by the live
# instance is minified at image-build time (see Dockerfile).

build:
	docker compose build

up:
	docker compose up -d --build

down:
	docker compose down

logs:
	docker compose logs -f

clean:
	docker compose down -v 2>/dev/null || true
	rm -rf app/node_modules app/data/uploads/*
