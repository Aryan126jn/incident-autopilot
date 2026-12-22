# ADR 0007: Models and endpoints in config

Status: Accepted (2026-12-23)

**Context:** hosted models are retired often.

**Decision:** keep models, URLs and limits in `config.yaml`, and keys in environment variables
(Twelve-Factor App).

**Alternatives considered:** constants in Python, or environment variables for everything.

**Consequences:** changing a model is a one-line edit. The file is not validated yet.
