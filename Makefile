.PHONY: up down reset logs seed migrate lint typecheck test e2e check backend-check frontend-check eval report deploy-db

BACKEND = cd backend && uv run

up: .env
	docker compose up -d --build --wait

.env:
	cp .env.example .env

down:
	docker compose down

reset: ## delete all data and start again
	docker compose down -v

logs:
	docker compose logs -f

seed: ## re-create demo_db data from scratch (deterministic)
	$(BACKEND) python -m app.seed

migrate:
	$(BACKEND) alembic upgrade head

migrations-check: ## CI only: models match the migrations, and every migration downgrades and upgrades again (wipes app_db)
	$(BACKEND) alembic check
	$(BACKEND) alembic downgrade base
	$(BACKEND) alembic upgrade head

FRONTEND = cd frontend && npm run --silent

lint:
	$(BACKEND) ruff check .
	$(BACKEND) ruff format --check .
	$(FRONTEND) lint

typecheck:
	$(BACKEND) mypy app tests
	$(FRONTEND) typecheck

test:
	$(BACKEND) pytest -q

e2e: ## Playwright; needs Postgres running (make up, or docker compose up -d db)
	$(FRONTEND) e2e

backend-check:
	$(BACKEND) ruff check .
	$(BACKEND) ruff format --check .
	$(BACKEND) mypy app tests
	$(BACKEND) pytest -q

frontend-check:
	$(FRONTEND) lint
	$(FRONTEND) typecheck

check: lint typecheck test e2e

# Free hosting (docs/DEPLOY.md): set up the managed Postgres named in .env.deploy, migrate, seed,
# then run the database tests against it to show which safety layers hold there.
DEPLOY_ENV_FILE ?= ./.env.deploy
DEPLOY_ENV = set -a && . $(DEPLOY_ENV_FILE) && set +a
deploy-db:
	$(DEPLOY_ENV) && docker run --rm -e ADMIN_DATABASE_URL -e APP_DB_PASSWORD -e DEMO_OWNER_PASSWORD \
	  -e DEMO_READER_PASSWORD -v "$(CURDIR)/db:/db:ro" -v "$(CURDIR)/db/sql:/sql:ro" postgres:16 sh /db/managed_setup.sh
	$(DEPLOY_ENV) && cd backend && uv run alembic upgrade head && uv run python -m app.seed --if-empty
	-$(DEPLOY_ENV) && cd backend && uv run pytest -q tests/test_role.py tests/test_setup.py tests/test_runner.py

eval: ## run the eval: make eval SPLIT=test CONFIG="a b c d"
	$(BACKEND) python -m app.evaluate run --split $(or $(SPLIT),dev) --config $(or $(CONFIG),d)

report:
	$(BACKEND) python -m app.evaluate report
