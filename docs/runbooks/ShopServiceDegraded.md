# ShopServiceDegraded

**Severity label:** warning

## Meaning
At least one wanted replica has been unavailable for 1 minute.

## Impact
Capacity is reduced and requests may fail. Losing the remaining replicas is a full outage.

## First checks (read-only)
1. `kubectl -n shop get deploy,pods`
2. `kubectl -n shop describe pod <pod that is not ready>`
3. `kubectl -n shop rollout history deployment/<service>`
4. `kubectl -n shop get events --sort-by=.lastTimestamp`

## What to look for
- **Only the new pods fail:** the last release is the first suspect. The old replicas still serve users.
- **Pods are Pending:** compare their requests with the free capacity in `kubectl describe node`.
- **Pods restart:** also follow [ShopServiceRestarting](ShopServiceRestarting.md).

## Fix
- The agent normally sends a finding or a proposal to Telegram. Check its evidence before you approve.
- If the last release caused it: `kubectl -n shop rollout undo deployment/<service>`
- Do not delete the healthy old pods while you investigate.

## Escalate
Escalate if the number of ready replicas keeps falling, or if the cause is missing configuration.
