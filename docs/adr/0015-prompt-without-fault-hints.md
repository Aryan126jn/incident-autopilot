# ADR 0015: System prompt with general principles only

Status: Accepted (2026-12-24)

**Context:** The demo faults are known in advance. A prompt that links symptoms to causes would score well without showing any ability to investigate.

**Decision:** The prompt holds general SRE practice only: start broad, test a hypothesis, ask what changed, cite evidence, escalate when unsure. It contains no fault names and no symptom-to-cause rules. Failures are fixed in the tools first, then with general principles, and rules that must hold are enforced in code.

**Alternatives considered:**

- A symptom lookup table: higher scores on known faults, but the evaluation would measure the hints.
- Example investigations in the prompt: helpful to the model, but they cost tokens on every step and leak the kinds of faults expected.

**Consequences:** Results on unseen faults are meaningful. Some changes were still made after seeing failures, so Phase 8 needs faults that nobody has tuned against.
