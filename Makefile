.PHONY: setup lint format typecheck test check coverage ingest train forecast clean

UV ?= python -m uv

setup:
	$(UV) sync --dev --no-build
	$(UV) run pre-commit install

lint:
	$(UV) run ruff check .
	$(UV) run ruff format --check .

format:
	$(UV) run ruff check --fix .
	$(UV) run ruff format .

typecheck:
	$(UV) run python -m pyright

test:
	$(UV) run pytest

check: lint typecheck test

coverage:
	$(UV) run haryana-aqi discover-coverage

ingest:
	@echo "Phase 1 target: data ingestion will be implemented in Phase 1 after station approval."

train:
	@echo "Phase 4 target: model training will be implemented in Phase 4."

forecast:
	@echo "Phase 4/7 target: 72h forecast pipeline will be implemented in Phase 4+."

clean:
	rm -rf .mypy_cache .pytest_cache .ruff_cache htmlcov .coverage
