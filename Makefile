.PHONY: up down reset logs seed migrate lint typecheck test e2e check backend-check frontend-check eval report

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

eval: ## run the eval: make eval SPLIT=test CONFIG="a b c d"
	$(BACKEND) python -m app.evaluate run --split $(or $(SPLIT),dev) --config $(or $(CONFIG),d)

report:
	$(BACKEND) python -m app.evaluate report
