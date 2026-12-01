# Atajos del proyecto. `make` sin argumentos muestra la ayuda.
.DEFAULT_GOAL := help
.PHONY: help install env test lint format typecheck check run crawl spiders silver gold migration logs serve ui explorar clean

SPIDERS ?=
SPIDER ?=
PERSONA ?=
CRON ?=
ESQUEMA ?= alembic
ARGS ?=

help: ## Muestra esta ayuda
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  \033[36m%-10s\033[0m %s\n", $$1, $$2}'

install: ## Instala dependencias y Chromium para Playwright
	uv sync
	uv run playwright install chromium

env: ## Crea .env desde .env.example (no pisa uno existente)
	@test -f .env && echo ".env ya existe: no se modificó" || cp .env.example .env

test: ## Corre los tests (fixtures, sin red)
	uv run pytest

lint: ## ruff check + verificación de formato
	uv run ruff check
	uv run ruff format --check

format: ## Corrige lint y formatea
	uv run ruff check --fix
	uv run ruff format

typecheck: ## ty sobre src
	uv run ty check src

check: lint typecheck test ## lint + tipos + tests (no corre pre-commit: antes de un PR hazlo con `uv run pre-commit run --all-files`)

run: ## Pipeline completo; SPIDERS=a,b para solo algunos
	uv run daii run $(if $(SPIDERS),--spiders $(SPIDERS))

crawl: ## Un spider suelto, solo bronze y sin evaluar calidad: make crawl SPIDER=orcid [PERSONA=slug]
	@test -n "$(SPIDER)" || { echo "Uso: make crawl SPIDER=<spider> [PERSONA=<slug>]"; exit 1; }
	uv run scrapy crawl $(SPIDER) $(if $(PERSONA),-a persona=$(PERSONA))

spiders: ## Lista los spiders
	uv run daii spiders

silver: ## Prepara un candidato Silver desde bronze (imprime su build_id)
	uv run daii silver

gold: ## Publica en gold el último candidato de silver (otro: uv run daii gold --build-id <id>)
	uv run daii gold

migration: ## Nueva migración desde los modelos: make migration MSG="..." [ESQUEMA=logs] (por defecto, el esquema de gold)
	@test -n "$(MSG)" || { echo 'Uso: make migration MSG="descripción" [ESQUEMA=logs]'; exit 1; }
	db=$$(mktemp -u --suffix=.sqlite); trap 'rm -f $$db' EXIT; uv run alembic -n $(ESQUEMA) -x db=$$db upgrade head \
		&& uv run alembic -n $(ESQUEMA) -x db=$$db revision --autogenerate -m "$(MSG)"

logs: ## Últimos logs de data/logs.sqlite (ARGS="--nivel WARNING --spider orcid ...")
	uv run daii logs $(ARGS)

serve: ## Deployment programado en Prefect, queda en primer plano (CRON="..." opcional; default: lunes 06:00 UTC)
	uv run daii serve $(if $(CRON),--cron "$(CRON)")

ui: ## UI de Prefect en http://127.0.0.1:4200
	uv run prefect server start

explorar: ## Explorador de datos (Streamlit) en http://localhost:8501
	uv run daii explorar

clean: ## Borra cachés (no toca data/)
	rm -rf .pytest_cache .ruff_cache
	find . \( -path ./.venv -o -path ./data \) -prune -o -name __pycache__ -type d -exec rm -rf {} +
