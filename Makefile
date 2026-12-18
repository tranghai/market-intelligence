# Local data foundation: PostgreSQL on your machine, Qdrant and MinIO in Docker.
# Draft by Claude, 2026-12-17. Linux and macOS; on Windows use the commands in docs/RUN.md.
# Needs psql on PATH with PGHOST, PGPORT, PGUSER and PGPASSWORD set, Docker with the
# compose plugin, and a .env copied from .env.example.

COMPOSE := docker compose
DB      ?= $(shell grep -E '^MI_DB=' .env 2>/dev/null | cut -d= -f2 || echo mi)
DB      := $(if $(DB),$(DB),mi)
PSQL    := psql -X -d $(DB)

.PHONY: help env db up init qdrant check gaps registry-diff psql ps logs down destroy

help:
	@echo "make env            copy .env.example to .env (then edit the passwords)"
	@echo "make db             build the database on your PostgreSQL (skips if it exists)"
	@echo "make up             start Qdrant and MinIO and create the Qdrant collection"
	@echo "make init           run the Qdrant setup job again (it skips what exists)"
	@echo "make check          run db/checks/check_db.sql again (rolls back)"
	@echo "make gaps           show what each dataset still lacks before it may be fetched"
	@echo "make registry-diff  compare registry/w1_export.yaml with the catalog"
	@echo "make psql           open psql on the database"
	@echo "make down           stop Qdrant and MinIO, keep the data"
	@echo "make destroy        stop them and DELETE the Qdrant and MinIO volumes"

env:
	@test -f .env && echo ".env exists, left as is" || (cp .env.example .env && echo "created .env: set the passwords now")

db:
	MI_DB=$(DB) bash infra/db_init.sh

up:
	$(COMPOSE) up -d
	$(COMPOSE) ps -a

init: qdrant

qdrant:
	$(COMPOSE) run --rm --build qdrant-init

check:
	$(PSQL) -v ON_ERROR_STOP=1 -f db/checks/check_db.sql

gaps:
	echo "SELECT dataset_code, license_status, gaps FROM catalog.v_registry_gaps ORDER BY 1;" | $(PSQL)

registry-diff:
	$(COMPOSE) --profile tools run --rm --build tools python scripts/registry_diff.py registry/w1_export.yaml

psql:
	$(PSQL)

ps:
	$(COMPOSE) ps

logs:
	$(COMPOSE) logs --tail=100

down:
	$(COMPOSE) down

destroy:
	@echo "This deletes the local Qdrant vectors and MinIO objects (not the database). Ctrl-C within 5 seconds to stop."
	@sleep 5
	$(COMPOSE) --profile tools down -v
