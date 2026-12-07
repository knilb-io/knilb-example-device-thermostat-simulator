RUN ?= pipenv run

.PHONY: check lint type test docs wheel

check: lint type test

lint:
	$(RUN) ruff check src tests docs
	$(RUN) ruff format --check src tests docs

type:
	$(RUN) mypy

test:
	$(RUN) pytest

docs:
	$(RUN) python docs/generate.py

wheel:
	rm -rf dist
	$(RUN) python -m build --wheel
