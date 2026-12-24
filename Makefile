PYTHON ?= python
VENV_PYTHON := .venv/bin/python
EXAMPLE ?= __main__
STYLE ?= auto

.PHONY: check setup format lint test demo compare-eta docs build check-release clean clean-all cleanall

check: setup
	$(VENV_PYTHON) scripts/verify.py

setup: .venv/.installed

$(VENV_PYTHON):
	$(PYTHON) -m venv .venv
	$(VENV_PYTHON) -m pip install --upgrade pip

.venv/.installed: pyproject.toml src/ansi_footer/__init__.py README.md | $(VENV_PYTHON)
	$(VENV_PYTHON) -m pip install -e ".[dev,docs]"
	touch $@

format: setup
	$(VENV_PYTHON) -m ruff format src tests examples scripts docs

lint: setup
	$(VENV_PYTHON) scripts/verify.py lint

test: setup
	$(VENV_PYTHON) scripts/verify.py test

# make demo EXAMPLE=subtotals STYLE=dark
demo: setup
	$(VENV_PYTHON) "examples/$(EXAMPLE).py" --style "$(STYLE)"

compare-eta: setup
	$(VENV_PYTHON) scripts/compare_estimators.py

docs: setup
	$(VENV_PYTHON) -m ty check docs/conf.py
	$(VENV_PYTHON) -m sphinx -W --keep-going -d build/doctrees -b html docs build/docs

build: setup
	$(VENV_PYTHON) scripts/verify_distributions.py

# make check-release TAG=vX.Y.Z
check-release: setup
	$(VENV_PYTHON) scripts/check_release_version.py "$(TAG)" --check-installed

clean:
	rm -rf build dist .mypy_cache .ruff_cache __pycache__ src/ansi_footer.egg-info
	find src tests scripts examples docs -type d -name __pycache__ -prune -exec rm -rf {} +

clean-all: clean
	rm -rf .venv

cleanall: clean-all
