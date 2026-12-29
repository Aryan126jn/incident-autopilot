# 0056. Coverage gate: 95% for safety code, 80% overall

## Context

There were many tests, but nobody knew which lines they never ran.

## Decision

Measure lines and branches. The code that decides, approves, writes and verifies needs 95%. The whole project needs 80%.

Tests follow the test pyramid: many offline tests, a few smoke tests on a real cluster (marker `cluster`), and a separate evaluation for the agent.

## Alternatives considered

- **One threshold for everything:** a high one forces weak tests for code around the LLM, a low one hides gaps in the safety code.

## Consequences

- The gate found refusal paths without a test. They are tested now.
- Coverage shows what is untested. It does not prove that a covered line is right.
- `core/agent.py`, `core/llm.py` and `core/triage.py` have low coverage. They are frozen, and the evaluation exercises them.
