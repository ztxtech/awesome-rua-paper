PYTHON ?= python3
VENV ?= .venv
RUN_PYTHON := $(if $(wildcard $(VENV)/bin/python),$(VENV)/bin/python,$(PYTHON))
DAYS ?= 14
LIMIT ?= 25
QUERY_ARGS ?= --source journal --sort citations --limit 10

.PHONY: install validate build site test lint refresh discover query clean-caches

install:
	$(PYTHON) -m venv $(VENV)
	$(VENV)/bin/python -m pip install -e '.[dev,docs]'

validate:
	$(RUN_PYTHON) -m rua_awesome validate

build:
	$(RUN_PYTHON) -m rua_awesome build

site: build
	$(RUN_PYTHON) -m mkdocs build --strict

test:
	$(RUN_PYTHON) -m pytest -q

lint:
	$(RUN_PYTHON) -m ruff check src tests scripts

refresh:
	$(RUN_PYTHON) -m rua_awesome refresh --max-workers 4

discover:
	$(RUN_PYTHON) -m rua_awesome discover --days $(DAYS) --limit $(LIMIT)

query:
	$(RUN_PYTHON) -m rua_awesome query $(QUERY_ARGS)

clean-caches:
	find src tests -type d -name __pycache__ -prune -exec rm -rf {} +
	rm -rf .pytest_cache .ruff_cache .mypy_cache .validation
