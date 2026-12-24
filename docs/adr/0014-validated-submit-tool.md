# ADR 0014: Final answer through a validated submit tool

Status: Accepted (2026-12-24)

**Context:** Later code will act on the diagnosis, so it needs a fixed structure on both providers. Groq's structured-output mode cannot be combined with tool use, and Groq cannot guarantee that a model calls a tool even when one is required.

**Decision:** The model finishes by calling `submit_diagnosis`. Python validates the fields, allowed values, evidence and consistency. One repair is allowed. Any failure becomes an "escalate" result.

**Alternatives considered:**

- JSON schema mode: strong guarantees, but not available together with tools on Groq.
- A separate final request in JSON mode: works, but resends the whole history.
- Parsing free text: fragile.
- Pydantic: a good fit, but a small hand-written validator is easier to explain and also needs the custom evidence checks.

**Consequences:** The same mechanism works on both providers, and unsafe output is never passed on. Validation proves that an answer is well formed, not that it is true.
