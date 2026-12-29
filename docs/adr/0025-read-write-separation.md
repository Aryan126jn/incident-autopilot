# 0025: Separate reading and writing in code, with RBAC planned

## Context
The agent must be able to investigate but never change anything.

## Decision
Keep write functions in `tools/write.py`, outside every tool list the LLM sees. Tests check that the lists do not overlap and that no other module runs a changing kubectl command.

## Alternatives considered
- **One tool list with a confirmation step:** one bug away from an unapproved change.
- **Separate Kubernetes service accounts (RBAC):** stronger, because the cluster enforces it. Planned as a second layer.

## Consequences
- The LLM can only ask for a write; the request fails as an unknown tool and is logged.
- Both paths used the same administrator credentials until RBAC was added in Phase 9, see [ADR 0054](0054-three-least-privilege-identities.md).
