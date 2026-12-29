# ShopServiceUnavailable

**Severity label:** critical

## Meaning
The service has had no ready endpoint for 1 minute.

## Impact
Every request to this service fails.

## First checks (read-only)
1. `kubectl -n shop get deploy,pods,svc`
2. `kubectl -n shop get endpointslices`
3. `kubectl -n shop describe svc <service>`
4. `kubectl -n shop get events --sort-by=.lastTimestamp`

## What to look for

| You see | Likely area |
|---|---|
| Pods are Ready, but there are no endpoints | The Service selector does not match the pod labels |
| Pods are Running, but not Ready | Readiness probe |
| ImagePullBackOff | Image name or tag |
| CrashLoopBackOff | Start command, configuration or memory |
| CreateContainerConfigError | Missing Secret, ConfigMap or key |
| Pending | CPU or memory request does not fit the node |

## Fix
- The agent normally sends a finding or a proposal to Telegram. Check its evidence before you approve.
- If a recent release caused it: `kubectl -n shop rollout undo deployment/<service>`
- Confirm: `kubectl -n shop rollout status deployment/<service>`

## Escalate
Escalate to the service owner for a missing Secret, missing configuration or a wrong Service selector. Never paste secret values into a chat or a ticket.
