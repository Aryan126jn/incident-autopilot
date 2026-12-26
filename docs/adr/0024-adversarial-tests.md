# 0024: Adversarial tests as evidence for the safety claims

## Context
"The agent cannot do harm" is only a claim until someone tries to break it.

## Decision
Commit tests that attack the safety layer: forged, expired and reused approvals, system namespaces, unlisted actions, argument injection, injected instructions in the diagnosis, and write tools requested by the agent. A fake cluster replaces kubectl at the process level, so the real argument lists are tested.

## Alternatives considered
- **Manual checks:** not repeatable.
- **Tests on a real cluster:** more realistic, but slow and hard to run in CI.

## Consequences
- 191 tests run in about 3 seconds with no cluster and no LLM.
- The fake cluster can differ from the real one, so live runs are still needed (`docs/results/phase-4-remediation.md`).
- Injection is tested through the diagnosis, not yet through a real pod log and a live LLM.
