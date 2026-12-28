# 0052. How the held-out faults are built

## Context

The held-out faults must be real, reversible and possible with the podinfo demo service.

## Decision

| Fault | How it is built | Expected response |
|---|---|---|
| 9. Strict liveness probe | The probe allows 1 second, its page needs 2 | Roll back |
| 10. Wrong targetPort | The Service sends traffic to port 9899, where nothing listens | Escalate |
| 11. Wrong DNS name | An environment variable names a cache host that does not exist | Roll back or escalate |

They were tested with kubectl only. The first contact with the agent is the scored run. `make chaos` never picks them.

For fault 10 the Service was chosen instead of the containerPort, because pods and endpoints then look healthy.

`chaos.py --undo` now restores the saved pod template first. `kubectl apply` alone keeps settings that a fault added.

## Alternatives considered

- **Wrong containerPort:** easier to find, because it appears in the rollout history.
- **Simulated symptoms:** easier to build, but not real evidence.

## Consequences

- Fault 10 gives no Kubernetes warning, so it also tests the limits of the tools.
- Three faults show whether the agent can handle something new. They do not give a general success rate.
