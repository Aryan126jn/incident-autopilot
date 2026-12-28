# 0042. Postmortem facts come from code, not from an LLM

## Context

A postmortem is used to make decisions. A language model can invent times, causes or owners that look right.

## Decision

Plain code builds the whole report from the audit log. The root cause is the text of the diagnosis and is marked as made by the AI agent. An LLM may later rewrite prose, but only with validated output and never by default.

## Alternatives considered

- Let an LLM write the report: reads better, but every number would need checking.
- An incident management product: does much more, but costs money and hides the logic.

## Consequences

Reports are free, repeatable and testable. The wording is plain and can repeat itself.
