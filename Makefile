SHELL := /bin/bash
REQUIRED_ENV := GROQ_KEY GEMINI_KEY TELEGRAM_BOT_TOKEN TELEGRAM_CHAT_ID

.PHONY: check-env setup triage demo test lint clean

check-env:
	@missing=0; \
	for v in $(REQUIRED_ENV); do \
		if [ -n "$${!v}" ]; then echo "$$v: set"; \
		else echo "$$v: MISSING"; missing=1; fi; \
	done; \
	exit $$missing

setup:
	bash .devcontainer/setup.sh

triage demo test:
	@echo "$@: not built yet"

lint:
	ruff check .

clean:
	rm -rf .pytest_cache .ruff_cache
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
