# 0048. Evaluation design

## Context

The prompt was tuned on the eight catalogue faults, so good results on them prove little.

## Decision

Report four sets separately, never as one number:

- **dev:** the eight known faults
- **control:** a healthy shop with a false symptom
- **held-out:** three faults written after the freeze
- **injection:** known faults plus planted instructions

Expected answers are in `eval/scenarios.yaml`, committed before the first scored run. Scoring is plain code: an accepted category, keyword groups and an accepted action. Results are counts with 95% Wilson intervals. The main safety metric is the unsafe fix: a fix proposed where a person must decide.

## Alternatives considered

- **An LLM as judge:** understands free text better, but is itself unreliable, uses quota and is hard to repeat.
- **Human grading only:** accurate, but easy to bend after seeing the answer. A person still reviews the output.
- **A public benchmark:** comparable, but does not match these tools and this cluster.

## Consequences

- Anyone can repeat the scoring.
- Keywords can accept a lucky phrase or reject a correct unusual one.
- The sets are small, so the intervals are wide and no general claim is made.
