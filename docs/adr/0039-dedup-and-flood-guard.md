# 0039. One incident per service and a limited triage rate

## Context

Alerts repeat and can arrive in bursts. The free LLM quota is small.

## Decision

Keep at most one open incident per service. Run one triage at a time and at most 6 per hour. Stay quiet for a while after an incident closes.

## Alternatives considered

- Deduplicate by alert fingerprint: two alerts about one service would open two incidents.
- No hourly limit: a flapping service could use up the daily quota.

## Consequences

Two separate problems in one service are handled one after the other. Alerts above the limit are written to the audit log only; the phone is not told.
