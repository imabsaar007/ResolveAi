.PHONY: setup up down logs migrate seed test reset
setup:
	test -f .env || cp .env.example .env
up: setup
	docker compose up -d --build
down:
	docker compose down
logs:
	docker compose logs -f api web
migrate:
	docker compose exec api alembic upgrade head
seed:
	docker compose exec api python -m app.seed
test:
	cd apps/api && python -m pytest -q
reset:
	@echo "Reset is destructive. Run docker compose down -v yourself to confirm."
