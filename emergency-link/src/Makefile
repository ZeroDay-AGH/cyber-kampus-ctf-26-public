PYTHON ?= python3
IMAGE ?= ckctf-emergency-link:test

.PHONY: site run image

site:
	$(PYTHON) build.py

run: site
	$(PYTHON) app.py

image:
	docker build -t $(IMAGE) .
