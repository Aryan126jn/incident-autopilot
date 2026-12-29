# ShopServiceRestarting

**Severity label:** warning

## Meaning
A pod of this service restarted more than twice in 10 minutes.

## Impact
Requests can be dropped each time a pod restarts.

## First checks (read-only)
1. `kubectl -n shop get pods`
2. `kubectl -n shop describe pod <restarting pod>`
3. `kubectl -n shop logs <restarting pod> --previous`
4. `kubectl top pods -n shop`

## What to look for

| Last state in `describe` | Likely area |
|---|---|
| OOMKilled | Memory limit too low, or a memory leak |
| Error, with a message in the previous logs | Application, start command or configuration |
| Events show a failing liveness probe | Probe too strict, or the application is slow |

## Fix
- The agent normally sends a finding or a proposal to Telegram. Check its evidence before you approve.
- Raise a memory limit from observed use plus a margin, not by guessing.
- If the last release caused it: `kubectl -n shop rollout undo deployment/<service>`

## Escalate
Escalate if memory keeps growing after the limit was raised. That points to a leak, and a higher limit only delays the next restart.
