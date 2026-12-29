# 0061. Alert rules are tested like code

## Context

`promtool check rules` finds syntax errors. It cannot tell if an alert fires at the right time.

## Decision

`promtool test rules` runs every rule against made-up metrics: silent when healthy, silent before its waiting time, firing after it with the expected labels and text. A Python test fails if an alert has no such test, or if its text names a cause (ADR 0034).

One test records a known gap: a wrong `targetPort` breaks every request, but no alert fires, because all pods are ready.

## Alternatives considered

- **Only live tests with real faults:** slow, and timing problems are hard to repeat.

## Consequences

- If someone closes the gap, that test fails and reminds them to update the documents.
- Made-up metrics do not prove that kube-state-metrics keeps its metric names. The live demo covers that.
