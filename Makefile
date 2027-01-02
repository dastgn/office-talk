# Thin wrappers around docker compose, so the host only needs Docker.
# Without make, run the commands on the right directly.

.PHONY: up down logs migrate test lint smoke

up:
	docker compose up --build

down:
	docker compose down

logs:
	docker compose logs -f

# Apply any new database migrations to the dev database.
migrate:
	docker compose run --rm backend alembic upgrade head

# Starts Postgres and Mailpit if needed. The tests create their own officetalk_test database.
test:
	docker compose run --rm backend pytest

lint:
	docker compose run --rm --no-deps backend ruff check .
	docker compose run --rm --no-deps backend ruff format --check .
	docker compose run --rm --no-deps frontend npm run typecheck

# Needs the stack running (make up). Checks Caddy, the S3 stand-in, LiveKit and Mailpit.
smoke:
	sh scripts/smoke.sh
