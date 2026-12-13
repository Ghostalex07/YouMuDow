# YouMuDow development tasks
#
# Quick reference:
#   make install     - install package with dev dependencies
#   make run         - launch the desktop app
#   make test        - run the test suite
#   make coverage    - run tests with coverage report
#   make lint        - check lint rules (read-only)
#   make format      - auto-format and auto-fix lint issues
#   make format-check- verify formatting without modifying files
#   make typecheck   - run mypy
#   make check       - run every quality gate
#   make ci          - replicate the CI gates (lint, format, types, tests)

PYTHON := python3
PYTEST := PYTHONPATH=src $(PYTHON) -m pytest
MYPY := PYTHONPATH=src $(PYTHON) -m mypy

.PHONY: install run test coverage test-ui lint format format-check typecheck check ci

install:
	pip install -e ".[dev]"

run:
	$(PYTHON) -m youmudow.main

test:
	$(PYTEST)

coverage:
	$(PYTEST) --cov=src/youmudow --cov-report=term-missing

test-ui:
	@if [ -n "$$DISPLAY" ]; then \
		$(PYTEST) tests/integration; \
	elif command -v xvfb-run >/dev/null 2>&1; then \
		xvfb-run -a $(PYTEST) tests/integration; \
	else \
		echo "test-ui needs a display or xvfb-run"; \
		exit 1; \
	fi

lint:
	ruff check src/ tests/

format:
	ruff format src/ tests/
	ruff check --fix src/ tests/

format-check:
	ruff format --check src/ tests/
	ruff check src/ tests/

typecheck:
	$(MYPY)

check: lint format-check typecheck test

ci:
	$(PYTHON) -m ruff check src/ tests/
	$(PYTHON) -m ruff format --check src/ tests/
	$(MYPY)
	$(PYTEST) --cov=src/youmudow --cov-report=term-missing
