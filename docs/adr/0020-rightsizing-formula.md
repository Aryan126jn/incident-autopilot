# 0020: Size from observed use plus a margin

## Context
The LLM proposes only an action type (ADR 0016), so code must choose the value and be able to explain it.

## Decision
Recommend the highest current use of a healthy replica plus 50%, rounded up. The minimum safe value uses 20%. For CPU, never go below the request of a healthy replica, because idle use says little about load. The numbers are in `policy.yaml`.

This is the idea behind the Kubernetes Vertical Pod Autoscaler: observed use plus a safety margin.

## Alternatives considered
- **Double the current limit:** simple, but unrelated to need.
- **Install the Vertical Pod Autoscaler:** needs history and more components.
- **Let the LLM choose:** not repeatable or testable.

## Consequences
- The formula is shown to the person who approves.
- metrics-server shows current use, not the peak, which is why the margin is large. Prometheus could improve this in Phase 6.
- Without a healthy replica to measure, no value is suggested.
