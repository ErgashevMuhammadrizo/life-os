PYTHON := .venv/bin/python
.PHONY: setup migrate run test lint backup health

setup:
	python3.12 -m venv .venv
	$(PYTHON) -m pip install -r requirements.txt
	@test -e .env || (umask 077 && cp .env.example .env)
	chmod 600 .env

migrate:
	$(PYTHON) -m app.main migrate

run:
	$(PYTHON) -m app.main run

test:
	$(PYTHON) -m pytest -q --cov=app --cov-report=term-missing

lint:
	$(PYTHON) -m compileall -q app
	$(PYTHON) -m ruff check .
	$(PYTHON) -m ruff format --check .

backup:
	$(PYTHON) -m app.main backup

health:
	$(PYTHON) -m app.main health
