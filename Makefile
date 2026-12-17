# Local data foundation: PostgreSQL 16, Qdrant, MinIO. Draft by Claude, 2026-12-17.
# Needs Docker with the compose plugin and a .env copied from .env.example.

COMPOSE := docker compose
DB      ?= $(shell grep -E '^MI_DB=' .env 2>/dev/null | cut -d= -f2 || echo mi)
DB      := $(if $(DB),$(DB),mi)
PSQL    := $(COMPOSE) exec -T postgres sh -c 'psql -X -U "$$POSTGRES_USER" -d $(DB)'

.PHONY: help env up init db buckets qdrant check gaps registry-diff psql ps logs down destroy

help:
	@echo "make env            copy .env.example to .env (then edit the passwords)"
	@echo "make up             start postgres, qdrant, minio"
	@echo "make init           build the database, create buckets and the Qdrant collection"
	@echo "make check          run db/checks/check_db.sql again (rolls back)"
	@echo "make gaps           show what each dataset still lacks before it may be fetched"
	@echo "make registry-diff  compare registry/w1_export.yaml with the catalog"
	@echo "make psql           open psql on the database"
	@echo "make down           stop the stack, keep the data"
	@echo "make destroy        stop the stack and DELETE all local data volumes"

env:
	@test -f .env && echo ".env exists, left as is" || (cp .env.example .env && echo "created .env: set the passwords now")

up:
	$(COMPOSE) up -d postgres qdrant minio
	$(COMPOSE) ps

init: db buckets qdrant

db:
	$(COMPOSE) --profile init run --rm db-init

buckets:
	$(COMPOSE) --profile init run --rm minio-init

qdrant:
	$(COMPOSE) --profile init run --rm --build qdrant-init

check:
	$(COMPOSE) exec -T postgres sh -c 'psql -X -v ON_ERROR_STOP=1 -U "$$POSTGRES_USER" -d $(DB)' < db/checks/check_db.sql

gaps:
	echo "SELECT dataset_code, license_status, gaps FROM catalog.v_registry_gaps ORDER BY 1;" | $(PSQL)

registry-diff:
	$(COMPOSE) --profile tools run --rm --build tools python scripts/registry_diff.py registry/w1_export.yaml

psql:
	$(COMPOSE) exec postgres sh -c 'psql -X -U "$$POSTGRES_USER" -d $(DB)'

ps:
	$(COMPOSE) ps

logs:
	$(COMPOSE) logs --tail=100

down:
	$(COMPOSE) down

destroy:
	@echo "This deletes the local database, vectors and objects. Ctrl-C within 5 seconds to stop."
	@sleep 5
	$(COMPOSE) --profile init --profile tools down -v
