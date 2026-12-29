# RBAC

**Files:** `k8s/rbac/`, `tools/access.py`, `scripts/rbac_kubeconfigs.sh`, `scripts/rbac_check.sh`, `scripts/rbac_same.py`

## What it does

Kubernetes itself limits each part of the system. The Python checks stay as a second layer.

| Identity | Used by | May | May not |
|---|---|---|---|
| READER | Triage tools (the LLM side) | Read pods, logs, events, deployments, replicasets, services, endpoints, configmaps and pod metrics in `shop` | Read Secrets, write, see other namespaces |
| PLANNER | Recommendation, sizing, verification | The same, plus nodes, a list of all pods and the Prometheus service | Read Secrets, write, read logs outside `shop` |
| FIXER | `tools/write.py` | Get and patch Deployments, read ReplicaSets in `shop` | Create, delete, read Secrets or logs |

The administrator login is only for setup, fault injection and `make eval`.

| Command | What it does |
|---|---|
| `make rbac-up` | Creates the accounts and new 8-hour logins in `.state/kube/` |
| `make rbac-check` | Prints 30 allow and deny checks, fails on any difference |
| `make rbac-same` | Compares the 7 read-only tools under both logins |
| `make rbac-down` | Removes the logins and the accounts |

## How it works

1. `make triage`, `fix`, `notify` and `receiver` set `KUBECONFIG` to the READER login.
2. `tools/access.py` adds `--kubeconfig=` for PLANNER and FIXER to single commands.
3. If a login is missing or expired, the command stops. `RBAC=0` uses your own login and prints a warning.

## Key code

- `login()` returns no flag if `AUTOPILOT_KUBE_DIR` is not set. If it is set and the file is missing, it raises an error.
- `resourceNames: ["http:prometheus-server:80"]` allows one service. RBAC compares the exact text used in the request.
- `test_every_other_caller_chooses_an_identity` fails if new code calls Kubernetes without choosing a login.
- `ask_metrics()` in `rbac_check.sh` sends a SubjectAccessReview, because `can-i` needs the metrics API to exist.

## Failure modes

| Problem | What happens |
|---|---|
| Token expired | The command stops and says `run make rbac-up` |
| A permission is missing | Kubernetes answers Forbidden, no fix is offered, nothing changes |
| PLANNER cannot reach Prometheus | Sizing falls back to current use and says so |
| `make shop-down` | Deletes the roles in `shop` too. Run `make rbac-up` after `make shop-up` |

## Limits

- All three logins are on one machine. Whoever controls it has all of them.
- RBAC decides who may patch a Deployment, not which value is safe. `policy.yaml` does that.
