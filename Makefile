.PHONY: dev up down test reset-db install logs

## Start everything with docker compose
up:
	docker compose up --build

## Start in background
up-d:
	docker compose up --build -d

## Stop everything
down:
	docker compose down

## Run backend in dev mode (no Docker, hot-reload)
dev:
	cd backend && uvicorn locksim.main:app --reload --host 0.0.0.0 --port 3001

## Install backend Python dependencies locally
install:
	cd backend && pip install -e ".[dev]"

## Run tests
test:
	cd backend && pytest tests/ -v

## Reset the database (deletes all virtual locks/accounts)
reset-db:
	rm -f data/locksim.db
	mkdir -p data
	cd backend && alembic upgrade head
	@echo "Database reset complete."

## View logs from docker compose
logs:
	docker compose logs -f
