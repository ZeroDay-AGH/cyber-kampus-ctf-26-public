PYTHON ?= python3
IMAGE ?= ckctf-asteroid-relay:test

.PHONY: run test image

run:
	$(PYTHON) app.py

test:
	$(PYTHON) tests/test_flow.py

image:
	docker build -t $(IMAGE) .
