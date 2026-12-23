# ADR 0011: Real, reversible faults with hidden ground truth

Status: Accepted (2026-12-23)

**Context:** The agent needs realistic failures, and its diagnosis must be scored against a known cause that it cannot see.

**Decision:** Use a small script that makes real changes through kubectl. It follows chaos engineering practice: confirm a healthy steady state, limit the blast radius to one fault on one service, and always provide an undo. Ground truth is stored in the gitignored `.state/` directory, outside the cluster. Undo verifies that the settings match those saved before the fault.

**Alternatives considered:**

- Chaos Mesh or LitmusChaos: more components to run than this small cluster needs.
- Simulated errors: would not produce genuine Kubernetes evidence.
- Marking faults with labels: would leak the answer to the agent.

**Consequences:** Every fault leaves authentic evidence and can be repeated. Combined faults, network faults and node failures are not covered.
