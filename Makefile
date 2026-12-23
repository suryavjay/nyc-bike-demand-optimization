PYTHON ?= $(shell for p in python3.11 python3.12 python3.13 python3; do command -v $$p >/dev/null && $$p -c 'import sys; assert sys.version_info >= (3,11)' 2>/dev/null && { echo $$p; break; }; done)
PY := .venv/bin/python
export PYTHONUTF8=1
export PYTHONDONTWRITEBYTECODE=1
.PHONY: setup download data test all
all: test
setup: .venv/.ready
.venv/.ready: requirements.txt requirements-hyper.txt
	@if command -v uv >/dev/null; then \
	  uv venv --allow-existing --python "$${PYTHON_VERSION_OVERRIDE:-$(if $(PYTHON),$(PYTHON),3.11)}" .venv && \
	  uv pip install --python $(PY) -r requirements.txt && \
	  (uv pip install --python $(PY) -r requirements-hyper.txt || echo 'Hyper unavailable, using CSV'); \
	else \
	  test -n "$(PYTHON)" && $(PYTHON) -m venv .venv && \
	  $(PY) -m pip install -r requirements.txt && \
	  ($(PY) -m pip install -r requirements-hyper.txt || echo 'Hyper unavailable, using CSV'); \
	fi
	@touch $@
download: setup
	$(PY) -m src.download
data: download
	$(PY) -m src.build_star
test: data
	$(PY) -m src.metrics
	$(PY) -m pytest -q -s
	$(PY) powerbi/validate_model.py
	$(PY) tableau/validate_workbook.py
	$(PY) tableau/package.py
