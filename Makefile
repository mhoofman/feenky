PYTHON ?= python3
PYTHON_YAML ?= $(shell if $(PYTHON) -c 'import yaml' 2>/dev/null; then echo "$(PYTHON)"; elif /usr/bin/python3 -c 'import yaml' 2>/dev/null; then echo "/usr/bin/python3"; else echo "$(PYTHON)"; fi)

ACTIONLINT_IGNORES := -ignore 'property "workflow_(repository|sha)" is not defined'

.PHONY: help ci test validate lint format

help: ## Show available targets
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-12s %s\n", $$1, $$2}'

ci: test validate lint ## Run full local CI suite (test, validate, lint)

test: ## Run Python stdlib unit test suite
	$(PYTHON) -m unittest discover -s scripts/tests -v

validate: ## Validate workflow/action YAML, JSON schemas, bash syntax, and run-agy extractor
	$(PYTHON_YAML) scripts/validate_repo.py

lint: ## Run ruff, shellcheck, and actionlint
	ruff check scripts/
	shellcheck .devcontainer/post-create.sh
	actionlint $(ACTIONLINT_IGNORES)

format: ## Format Python scripts with ruff
	ruff format scripts/
