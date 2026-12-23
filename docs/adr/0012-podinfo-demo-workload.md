# ADR 0012: podinfo as the demo workload

Status: Accepted (2026-12-23)

**Context:** The shop needs small services with health endpoints, configuration through environment variables, and controllable memory use.

**Decision:** Run podinfo 6.17.0 for all three services, with a pinned tag and `--stress-memory=50`.

**Alternatives considered:**

- Write a custom service: more code to maintain, with no benefit to the agent.
- nginx: has no built-in memory load or separate health and readiness endpoints.
- podinfo 7.x: available, but its major-version changes were not reviewed and no feature from it is needed.

**Consequences:** Memory use is predictable, so the OOMKilled fault is real and repeatable. The services do not call each other, so cascading failures are not represented.
