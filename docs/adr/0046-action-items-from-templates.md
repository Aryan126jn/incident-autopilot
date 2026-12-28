# 0046. Action items from fixed templates

## Context

Action items are the most useful part of a postmortem, and the easiest part to invent.

## Decision

Choose items from fixed templates by outcome, applied change and root cause category. Each has a type (prevent, detect, mitigate) and a priority. A fix that was applied always adds "persist the change in source control", because the manifests in Git are not updated.

## Alternatives considered

- Let an LLM suggest items: more specific, but not repeatable and hard to check.
- Leave the section empty: honest, but no help.

## Consequences

Items are reliable but general. A person must add the specific ones and assign owners.
