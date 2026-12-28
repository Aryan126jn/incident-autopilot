# ShopServiceDegraded

**What it means for users:** the service still answers, but with less capacity.
Losing the remaining replicas is a full outage.

First checks (read-only):

1. `kubectl -n shop get deploy,pods`
2. `kubectl -n shop describe pod <pod that is not ready>`
3. `kubectl -n shop rollout history deployment/<service>`
4. `kubectl -n shop get events --sort-by=.lastTimestamp`
