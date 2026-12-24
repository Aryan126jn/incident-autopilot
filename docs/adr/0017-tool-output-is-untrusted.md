# ADR 0017: Tool output is treated as untrusted data

Status: Accepted (2026-12-24)

**Context:** Logs, events and ConfigMaps can contain text written by an attacker. The model reads that text and might follow instructions hidden in it. OWASP lists this as prompt injection (LLM01).

**Decision:** The prompt states that tool output is data, not instructions. The design does not depend on the model obeying: its tools are read-only, its answer is validated, and later writes will need a policy check and human approval.

**Alternatives considered:**

- Rely on the prompt alone: Checkpoint A showed that the model sometimes ignores prompt rules.
- Filter suspicious text from tool output: easy to bypass, and it could hide real evidence.
- A second model to detect injection: adds requests, and it can be fooled as well.

**Consequences:** A successful injection can cause a wrong diagnosis, but not a change to the cluster. A person approving an action must still check the evidence. No injection test has been run yet.
