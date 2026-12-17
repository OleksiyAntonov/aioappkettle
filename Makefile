# SPDX-FileCopyrightText: 2026 Oleksiy Antonov
# SPDX-License-Identifier: Apache-2.0
.DEFAULT_GOAL := help
UV ?= uv
PY ?= 3.14
# Same rule engine (markdownlint 0.42.2) as the VS Code markdownlint extension.
MARKDOWNLINT ?= npx --yes markdownlint-cli2@0.24.2
# English and German dictionaries; the German one is imported by cspell.json.
CSPELL ?= npx --yes -p cspell@10.7.0 -p @cspell/dict-de-de@4.1.5 cspell

.PHONY: help setup markdownlint spell lint format typecheck reuse test traceability traceability-check docs docs-serve check build clean \
	version-show version-check version-bump version-major version-minor version-patch

help: ## Show available targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "%-20s %s\n", $$1, $$2}'

setup: ## Create the virtual environment with all dev dependencies
	$(UV) sync --python $(PY)

lint: ## Run ruff lint and format checks
	$(UV) run ruff check .
	$(UV) run ruff format --check .

markdownlint: ## Lint all Markdown files (needs Node.js)
	$(MARKDOWNLINT)

spell: ## Spell-check all files in English and German (needs Node.js)
	$(CSPELL) --no-progress --dot "**"

format: ## Apply ruff fixes and formatting
	$(UV) run ruff check --fix .
	$(UV) run ruff format .

typecheck: ## Run strict mypy
	$(UV) run mypy

reuse: ## Check SPDX license headers (REUSE)
	$(UV) run reuse lint

test: ## Run tests with coverage
	$(UV) run pytest --cov --cov-report=term

traceability: ## Regenerate the traceability matrix and src/aioappkettle/requirements.json
	$(UV) run python scripts/traceability.py

traceability-check: ## Fail if the matrix or requirements manifest is stale or inconsistent
	$(UV) run python scripts/traceability.py --check

version-show: ## Show the library version
	$(UV) run python scripts/versioning.py show

version-check: ## Fail on an invalid version or changelog
	$(UV) run python scripts/versioning.py check

version-bump: ## Bump PART=major|minor|patch
	@test -n "$(PART)" || { echo "usage: make version-bump PART=major|minor|patch"; exit 2; }
	$(UV) run python scripts/versioning.py bump $(PART)

version-major: ## Bump the MAJOR version (breaking API change)
	@$(MAKE) --no-print-directory version-bump PART=major

version-minor: ## Bump the MINOR version (new feature)
	@$(MAKE) --no-print-directory version-bump PART=minor

version-patch: ## Bump the PATCH version (bug fix)
	@$(MAKE) --no-print-directory version-bump PART=patch

docs: ## Build the documentation site (warnings are errors)
	$(UV) run sphinx-build -W --keep-going -b html docs docs/_build/html

docs-serve: ## Serve the documentation with live reload on http://127.0.0.1:8000
	$(UV) run sphinx-autobuild docs docs/_build/html

check: lint markdownlint spell typecheck reuse test traceability-check version-check docs ## Run every local quality gate

build: ## Build the sdist and wheel
	$(UV) build

clean: ## Remove build and cache artifacts
	rm -rf dist build .mypy_cache .ruff_cache .pytest_cache .coverage htmlcov docs/_build
