# 0036. Alert severity is not the incident SEV

## Context

Prometheus alerts carry a `severity` label. Incidents have SEV1 to SEV4.

## Decision

The label (critical or warning) is used only for routing. Our code computes the SEV from live replicas and endpoints when the incident is created.

## Alternatives considered

- Map critical to SEV1: wrong as soon as the situation changes after the alert fired.

## Consequences

Two scales exist, so the docs must name them clearly. The SEV shown on the phone always describes the current user impact.
