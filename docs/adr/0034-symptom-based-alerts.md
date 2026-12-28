# 0034. Alerts describe symptoms and never a cause

## Context

The agent's job is to find the cause. An alert that names a cause would give the answer away and make later evaluation worthless.

## Decision

Three rules cover what users feel: no ready endpoint, fewer replicas than wanted, and repeated restarts. Names, annotations and runbooks contain no cause. A test checks the rule texts for cause words.

## Alternatives considered

- One rule per known fault: many alerts for one problem, and blind to new faults.
- SLO burn-rate alerts: better for real traffic, but the shop has no users to measure.

## Consequences

This follows the Google SRE advice to alert on symptoms. The rules read Kubernetes state, not real requests, so a pod that is ready but answers wrongly raises no alert.
