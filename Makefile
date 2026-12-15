# Fartemis - local development helpers.
#
# Run `make` (or `make help`) for the target list.
#
# The local database is the host PostgreSQL cluster (see docs/backups.md);
# no DB container is required. The compose-* targets are for the optional
# cookiecutter docker stack.

PYTHON   ?= python3
VENV     ?= env
PY       ?= $(VENV)/bin/python
PIP      ?= $(VENV)/bin/pip
MANAGE   ?= $(PY) manage.py
HOST     ?= 127.0.0.1
PORT     ?= 8000
COMPOSE_FILE ?= docker-compose.local.yml
# pytest-xdist workers for `make test`; `PYTEST_WORKERS=0` forces a serial run.
PYTEST_WORKERS ?= auto

.DEFAULT_GOAL := help

.PHONY: help setup venv install env-check check db-status db-upgrade ui run test test-browser lint format secrets secrets-sync secrets-check release compose-up compose-down

help:
	@printf '%s\n' \
		'make setup         Create env/, install requirements, report env' \
		'make env-check     Report .env key names (no values)' \
		'make check         Run Django system checks' \
		'make db-status     Show migration status' \
		'make db-upgrade    Apply migrations' \
		'make ui            Start the dev server at $(HOST):$(PORT)' \
		'make test          Run the test suite (parallel; PYTEST_WORKERS=0 for serial)' \
		'make test-browser  Run the headless browser suite (needs chromium)' \
		'make lint          Lint with ruff' \
		'make format        Format with ruff' \
		'make secrets       Scan the tree for secrets' \
		'make secrets-sync  Sync required k8s secret keys from .env' \
		'make secrets-check Report required k8s secret keys (no writes)' \
		'make release       Build+push+deploy TAG to the cluster (make release TAG=x.y.z)' \
		'make compose-up    Start the docker-compose stack' \
		'make compose-down  Stop the docker-compose stack'

setup: install env-check

venv:
	$(PYTHON) -m venv $(VENV)

install: venv
	$(PIP) install -r requirements/local.txt

env-check:
	$(PY) -m tools.env show

check:
	$(MANAGE) check

db-status:
	$(MANAGE) showmigrations

db-upgrade:
	$(MANAGE) migrate

# Start the UX: system check + migrations, then the dev server.
ui: check db-upgrade
	$(MANAGE) runserver $(HOST):$(PORT)

run: ui

test:
	$(PY) -m pytest -n $(PYTEST_WORKERS)

test-browser:
	$(PY) -m pytest tests/browser -v --tb=short

lint:
	$(VENV)/bin/ruff check .

format:
	$(VENV)/bin/ruff format .

secrets:
	$(VENV)/bin/detect-secrets scan --exclude-files '\.env|\.secrets\.baseline'

# Sync the k8s Secret with the keys the deployment needs, sourced from .env.
# Values never printed; existing keys are not overwritten.
secrets-sync:
	$(PY) scripts/sync_secrets.py

secrets-check:
	$(PY) scripts/sync_secrets.py --check

# Release to the cluster: build+push the image, bump the manifests tag,
# commit+push, wait for ArgoCD. Running this IS the operator approval to deploy.
# Usage: make release TAG=0.1.2
release:
	@[ -n "$(TAG)" ] || { echo 'usage: make release TAG=x.y.z'; exit 1; }
	bash deploy/release.sh $(TAG)

compose-up:
	docker compose -f $(COMPOSE_FILE) up -d --remove-orphans

compose-down:
	docker compose -f $(COMPOSE_FILE) down
