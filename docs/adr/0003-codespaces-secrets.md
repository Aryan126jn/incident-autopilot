# ADR 0003: Repo-level Codespaces secrets, never files
Status: Accepted | Date: 2026-12-22

## Context
The project needs two LLM keys, a bot token and a chat ID, in a public repo.

## Decision
Store them as repo-level Codespaces secrets and read them from environment variables,
following the Twelve-Factor App config principle.

## Alternatives considered
- .env file: easy to commit by accident.
- User-level secrets: useful for sharing across repos, which is not needed here.
- Actions secrets: CI does not call the LLMs, so it should not hold the keys.
- Vault or a cloud secret manager: right for production, too heavy here.

## Consequences
Good: no secrets in Git, and access is limited to one repo.
Bad: any process in the codespace can read them, and changes need a restart.
