# SPDX-License-Identifier: Apache-2.0
# LibreSchedule developer entry points. Override PYTHON to use a venv, e.g.
#   make test PYTHON=backend/.venv/bin/python
SHELL := /bin/bash
PYTHON ?= python3
COMPOSE ?= docker compose --env-file .env -f deploy/docker-compose.yml

.PHONY: up down logs migrate test lint api-check api-gen web-gen web-gen-check web-dev api-dev

up:
	$(COMPOSE) up -d --build

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f --tail=100

migrate:
	$(COMPOSE) run --rm migrate

api-gen:
	$(PYTHON) scripts/check_openapi.py --update

api-check:
	$(PYTHON) scripts/check_openapi.py

lint:
	cd backend && $(PYTHON) -m ruff check . ../scripts && $(PYTHON) -m mypy libreschedule tests migrations
	cd frontend && npm run lint && npx tsc --noEmit

test:
	cd backend && $(PYTHON) -m pytest
	cd frontend && npm test -- --run

web-gen:
	cd frontend && npx openapi-typescript ../api-spec/openapi.yaml -o ./src/api/generated/schema.d.ts

web-gen-check:
	cd frontend && npx openapi-typescript ../api-spec/openapi.yaml -o ./.schema.generated.d.ts; \
	  if ! diff -u ./src/api/generated/schema.d.ts ./.schema.generated.d.ts; then \
	    rm -f ./.schema.generated.d.ts; \
	    echo "Generated TS client is out of date; run 'make web-gen' and commit."; \
	    exit 1; \
	  fi; \
	  rm -f ./.schema.generated.d.ts; \
	  echo "Generated TS client is up to date."

web-dev:
	cd frontend && npm run dev

api-dev:
	cd backend && $(PYTHON) -m uvicorn libreschedule.main:app --reload --host 127.0.0.1 --port 8000
