# Verifier

**File:** `core/verifier.py`

## What it does
Checks that a service really recovered after a change. A command that succeeded is not proof of recovery.

## Pass criteria
All must hold for 30 seconds in a row, within 180 seconds (`verifier` in `policy.yaml`):
- Kubernetes has processed the change and all pods use the new version;
- all replicas are ready;
- no pod has restarted since the change;
- the Service has one ready endpoint per replica;
- for memory fixes, every pod reports usage below its limit.

## Key code
- `check_health()` returns the current problems, and whether waiting can still help.
- `verify()` repeats it every 5 seconds. Any problem resets the 30 seconds.
- A restart after the change fails at once.
- `seconds_to_healthy` counts from the start of the check. The audit entry also has `change_started`, for recovery-time figures.

## Failure modes
| Problem | Result |
|---|---|
| Never healthy in time | fails with the last problems seen |
| Short API error | counted as a problem, then tried again |
| No memory data for a new pod | keeps waiting; fails at the time limit |

On failure it stops and shows the rollback command. It never tries another fix.
