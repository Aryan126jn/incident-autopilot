# 0040. A resolved alert closes a waiting incident

## Context

A person or Kubernetes can fix the problem while the incident still shows an Apply button.

## Decision

When every alert of a service has ended, an incident that still waits for a decision is closed as 'resolved by itself' and its buttons are removed. A running fix is not interrupted.

## Alternatives considered

- Leave the buttons until they expire: a late tap could change a healthy service.

## Consequences

Stale approvals cannot linger. A service that flaps can open several incidents, which the hourly limit contains.
