# Fault injector (chaos.py)

## What it does
Injects one real fault into one shop service, records the true cause, and restores the original settings.

## Usage
| Command | Effect |
|---|---|
| `python chaos.py` | Random fault on a random service, without revealing which |
| `python chaos.py --fault 3 --service cart` | A specific fault |
| `python chaos.py --undo` | Restore the service and reveal the fault |
| `python chaos.py --list` | List all faults |

## Faults
| # | Fault | Change made |
|---|---|---|
| 1 | OOMKilled | Memory limit lowered to 40Mi |
| 2 | ImagePullBackOff | Image tag that does not exist |
| 3 | CrashLoopBackOff | Misspelled command flag |
| 4 | Missing ConfigMap key | `LOG_LEVEL` removed, one pod deleted |
| 5 | Failing readiness probe | Probe points at the wrong port |
| 6 | Service has no endpoints | Selector matches no pods |
| 7 | Pod Pending | CPU request larger than the node |
| 8 | Missing Secret | Secret deleted, one pod deleted |

## How it works
**Inject:** refuse if a fault is active or the shop is unhealthy, choose the fault, save the truth and current settings, then make the change.

**Undo:** apply the manifest, remove any restart annotation, wait for the rollout, delete old ReplicaSets and events, then compare settings with the saved copy.

## Key code
- `FAULTS` maps each number to a name and the function that causes it.
- `.state/chaos-active.json` is both the ground truth and the lock against a second fault.
- `pick_random_fault()` chooses among the least-used faults, so all get covered.
- `read_settings()` reads Secret key names only, never values.

## Failure modes
- Interrupted injection: the state is saved first, so `--undo` still works.
- Undo times out: the active file is kept, so `--undo` can be run again.
- Undo reports different settings: something changed a field that `kubectl apply` does not manage. Inspect the service before continuing.
- Undo deletes all events in `shop`, not only those of the affected service.
