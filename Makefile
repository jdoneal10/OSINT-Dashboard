# Cartel OSINT Dashboard — developer commands.
# Postgres/PostGIS runs in Docker Compose; api, worker and web run natively (ADR 0001).

SHELL := /bin/bash
.DEFAULT_GOAL := help

BACKEND  := cd backend &&
FRONTEND := cd frontend &&
UV       := uv run

SOURCE  ?=
SINCE   ?=
FILE    ?=
ALL     ?=
DELETED ?=
REPROCESS ?=
FEED ?=
STAGE ?=

.PHONY: help setup dev db-up db-down db-reset db-migrate seed reference-inegi pipeline reextract eval basemap \
        test test-backend test-frontend lint lint-backend lint-frontend fmt ingest

help: ## List targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

setup: ## Install backend/frontend deps and pre-commit hooks
	$(BACKEND) uv sync
	$(FRONTEND) npm install
	uv tool install pre-commit
	pre-commit install

dev: db-up db-migrate ## Start db, api, worker and web
	uv run --project backend honcho start -f Procfile.dev

db-up: ## Start PostGIS and wait until healthy
	docker compose up -d --wait db

db-down: ## Stop PostGIS (data volume is kept)
	docker compose down

db-reset: ## Destroy the PostGIS volume and recreate it (asks first)
	@read -p "Delete ALL local database data? [y/N] " ans && [ "$$ans" = "y" ]
	docker compose down -v
	$(MAKE) db-up db-migrate

db-migrate: ## Apply Alembic migrations
	$(BACKEND) $(UV) alembic upgrade head

seed: ## Load cited reference data from data/reference (idempotent)
	$(BACKEND) $(UV) python -m app.reference.load

reference-inegi: ## Download (resumable, ~45 min) and load INEGI municipalities + gazetteer
	$(BACKEND) $(UV) python -m app.reference.inegi download
	$(BACKEND) $(UV) python -m app.reference.inegi load

pipeline: ## Enrichment pass: dedupe, local filter, Haiku extract, cluster, Admiralty, Sonnet
	$(BACKEND) $(UV) python -m app.enrich.pipeline $(if $(STAGE),--stage $(STAGE),)

reextract: ## Queue documents extracted under an older prompt (not v9, labeled or hand-corrected); the pipeline sends them as a Batch API job
	cd backend && uv run python -m app.enrich.extract --reextract $(if $(DRONES),--drones-only,) $(if $(SEIZURES),--seizures-only,) $(if $(UNLOCATED),--unlocated-seizures,) $(if $(CASH),--instruments,)

eval: ## Precision/recall report from hand labels -> docs/evaluations (MODELS=qwen3:4b,gemma3:4b to compare filters)
	cd backend && uv run python -m app.enrich.evaluate $(if $(MODELS),--compare-models $(MODELS)) $(if $(PROMPT),--prompt-version $(PROMPT)) $(if $(HAIKU),--haiku)

basemap: ## One-time: extract the local Protomaps basemap for the AOI
	./scripts/basemap.sh

test: test-backend test-frontend ## Run all tests

test-backend:
	$(BACKEND) $(UV) pytest

test-frontend:
	$(FRONTEND) npm test

lint: lint-backend lint-frontend ## ruff, mypy, eslint, prettier --check

lint-backend:
	$(BACKEND) $(UV) ruff check .
	$(BACKEND) $(UV) ruff format --check .
	$(BACKEND) $(UV) mypy

lint-frontend:
	$(FRONTEND) npm run lint
	$(FRONTEND) npm run format:check
	$(FRONTEND) npm run typecheck

fmt: ## Auto-format backend and frontend
	$(BACKEND) $(UV) ruff check --fix .
	$(BACKEND) $(UV) ruff format .
	$(FRONTEND) npm run format

ingest: ## Run one ingester: make ingest SOURCE=acled SINCE=2026-01-01 (see app/ingest/__main__.py)
	$(BACKEND) $(UV) python -m app.ingest $(SOURCE) $(if $(SINCE),--since $(SINCE),) \
		$(if $(FILE),--file "$(if $(filter /%,$(FILE)),$(FILE),$(CURDIR)/$(FILE))",) $(if $(ALL),--all,) $(if $(DELETED),--deleted,) $(if $(REPROCESS),--reprocess,) $(if $(FEED),--feed $(FEED),) $(if $(PROVIDER),--provider $(PROVIDER),) $(if $(TOPIC),--topic $(TOPIC),)
