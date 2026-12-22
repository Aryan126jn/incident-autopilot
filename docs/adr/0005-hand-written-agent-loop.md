# ADR 0005: Hand-written agent loop

Status: Accepted (2026-12-23)

**Context:** later phases add policy checks and human approval around tool calls.

**Decision:** write the loop in plain Python (ReAct pattern) with a hard step limit.

**Alternatives considered:** LangChain or similar. It offers more features, but adds
dependencies and makes the message history harder to see.

**Consequences:** every step is visible and testable, but we maintain retries and tracing.
