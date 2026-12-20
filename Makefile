PYTHON ?= python
export PYTHONIOENCODING := utf-8

.PHONY: ui test test-model eval run

# Builds the interface from frontend/ into veil/web/ (needs Node 22.18 or newer).
ui:
	cd frontend && npm ci && npm test && npm run build

test:
	$(PYTHON) -m pytest -q

test-model:
	$(PYTHON) -m pytest -q -m model

eval:
	$(PYTHON) -m evals.run

run:
	$(PYTHON) -m veil.app
