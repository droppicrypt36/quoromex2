# QUOROMEX 2.0 — common tasks. Run from the project root.
.PHONY: help install install-dev install-frontend run test test-cov test-frontend test-all \
        fixtures lint migrate migration docker-up docker-down clean

help:
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS=":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

install:          ## Install runtime dependencies
	pip install -r backend/requirements.txt

install-dev:      ## Install runtime + development dependencies
	pip install -r backend/requirements-dev.txt

install-frontend: ## Install the dashboard's test dependencies (jsdom only)
	cd frontend && npm install

run:              ## Start the API and dashboard at http://localhost:8000
	cd backend && uvicorn quoromex.main:app --reload --port 8000

test:             ## Run the test suite
	cd backend && python -m pytest

test-cov:         ## Run the test suite with a coverage report
	cd backend && python -m pytest --cov=quoromex --cov-report=term-missing

test-frontend:    ## Run the dashboard tests (jsdom)
	cd frontend && npm test

test-all:         ## Run backend and frontend tests
	$(MAKE) test
	$(MAKE) test-frontend

fixtures:         ## Re-record the dashboard's API fixtures from the real backend
	python frontend/tests/capture_fixtures.py

lint:             ## Lint with ruff
	cd backend && python -m ruff check quoromex tests

migrate:          ## Apply database migrations
	cd backend && python -m alembic upgrade head

migration:        ## Create a migration: make migration m="add x"
	cd backend && python -m alembic revision --autogenerate -m "$(m)"

docker-up:        ## Start PostgreSQL + API with Docker Compose
	docker compose up --build

docker-down:      ## Stop the Docker Compose stack
	docker compose down

clean:            ## Remove caches and local databases
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
	rm -rf backend/.pytest_cache backend/.ruff_cache .coverage htmlcov
	rm -f quoromex.db
