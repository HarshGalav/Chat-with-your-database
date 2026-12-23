.PHONY: up down reset logs seed migrate lint typecheck test check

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

lint:
	$(BACKEND) ruff check .
	$(BACKEND) ruff format --check .

typecheck:
	$(BACKEND) mypy app tests

test:
	$(BACKEND) pytest -q

check: lint typecheck test
