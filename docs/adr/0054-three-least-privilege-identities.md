# 0054. Three least-privilege Kubernetes identities

## Context

Every kubectl call used the same administrator login (ADR 0025). A bug in the Python checks could have reached the whole cluster.

## Decision

Three ServiceAccounts, each with only what it needs:

- **READER** for the triage tools: reads in `shop`, no Secrets.
- **PLANNER** for sizing and verification: the same, plus nodes, a list of all pods and one Prometheus service.
- **FIXER** for `tools/write.py`: get and patch Deployments, read ReplicaSets, in `shop` only.

READER is the default login of the process. PLANNER and FIXER are chosen for each command, because the receiver does several things at once and a global switch could give triage the wrong login. Logins are tokens that expire after 8 hours. A missing login is an error, never a silent return to administrator rights.

The accounts live in their own namespace, because whoever can create pods in a namespace can use its accounts.

## Alternatives considered

- **Two identities:** the part that reads untrusted logs would also see nodes and Prometheus.
- **OPA Gatekeeper or Kyverno:** they check the content of a change. Useful later, but RBAC is built in and answers the first question: who may do what.
- **Long-lived token Secrets:** they do not expire.

## Consequences

- Kubernetes refuses a forbidden action even if every Python check is skipped. This was tested.
- PLANNER can see pod settings in all namespaces, because free CPU on a node depends on all pods.
- Limits: all three login files are on the same machine, so whoever controls it has all three. RBAC cannot check values, such as "at most 512Mi". That stays in `policy.yaml`.
- `make eval` still uses the administrator login, because it injects faults.
