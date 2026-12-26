# Policy

**Files:** `policy.yaml`, `core/policy.py`, `core/quantities.py`

## What it does
Decides whether one exact change is allowed. The rules are data in `policy.yaml`; Python enforces them. Anything not explicitly allowed is denied.

## How it works
1. `load_policy()` reads the file and checks its exact shape and logic. A missing, garbled or contradictory file raises `PolicyError`, so nothing can be changed.
2. `check_action(action, state, policy)` compares an `Action` with facts read from the live cluster and returns `Decision(allowed, reasons)`.
3. An action is allowed only when the list of problems is empty.

## What is checked
| Check | Rule |
|---|---|
| Namespace | only `shop`; system namespaces are protected |
| Kind | deployments only |
| Action type | `set_resources`, `rollout_undo` |
| Diagnosis | must recommend this same action, with high or medium confidence |
| Freshness | the Deployment generation must be the one the proposal was based on |
| Memory limit | 64Mi to 512Mi, and inside the calculated safe range |
| CPU request | 25m to 500m, and inside the calculated safe range |
| Rollback | the revision must exist and not be the current one |

## Key code
- `SHAPE` describes the exact keys and types of the file. An unknown key is an error, so a typing mistake cannot silently disable a rule.
- `Action` and `State` are frozen dataclasses: they cannot be edited after creation.
- Values must use one spelling (`128Mi`, `50m`), so nothing can be read in two ways.
- `scale` has a value check but is not in `allowed_actions`, because it has no executor.

## Failure modes
| Problem | Result |
|---|---|
| Policy file missing or invalid | `make fix` stops before the investigation |
| A check crashes on odd data | counted as a problem, so denied |
| Someone edits `policy.yaml` | the change takes effect; Git review is the control |
