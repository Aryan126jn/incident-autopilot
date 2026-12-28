# 0041. Rollback targets must respect the policy bounds

## Context

In a live test the bot offered a rollback to a revision with a 48Mi memory limit. The policy minimum is 64Mi.

## Decision

Check the memory limit and CPU request of the target revision against policy.yaml. Outside the bounds, no fix is offered.

## Alternatives considered

- Only warn in the message: easy to overlook on a phone.
- Search for an older good revision: Kubernetes does not record which one was healthy.

## Consequences

Some rollbacks now need a person. Values and rollbacks follow the same limits.
