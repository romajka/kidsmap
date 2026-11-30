PYTHON ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)
QUALITY_WORKERS ?= 4

.PHONY: test-fast test-module test-all lint check test-visual

test-fast:
	$(PYTHON) scripts/dev_checks.py test-fast

test-module:
	$(PYTHON) scripts/dev_checks.py test-module $(M)

test-all:
	bash scripts/test_all_isolated.sh "$(PYTHON)" "$(QUALITY_WORKERS)"

lint:
	$(PYTHON) scripts/lint_changed.py

check:
	$(PYTHON) scripts/dev_checks.py check

test-visual:
	$(PYTHON) scripts/e2e/public_visual/run.py
