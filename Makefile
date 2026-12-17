.PHONY: setup lint format typecheck test check coverage ingest train reproduce forecast clean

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
	$(UV) run haryana-aqi ingest --mode latest

train:
	.venv\Scripts\python.exe scripts/run_phase4_experiments.py

reproduce:
	.venv\Scripts\python.exe scripts/reproduce_all.py

forecast:
	@echo "Phase 4/7 target: 72h forecast pipeline will be implemented in Phase 4+."

clean:
	rm -rf .mypy_cache .pytest_cache .ruff_cache htmlcov .coverage
