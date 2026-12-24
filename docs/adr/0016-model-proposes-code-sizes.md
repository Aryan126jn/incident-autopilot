# ADR 0016: The model proposes an action type, code calculates values

Status: Accepted (2026-12-24)

**Context:** Some fixes need numbers, such as a new memory limit. Language models can produce plausible but wrong numbers, and the same input can give different answers.

**Decision:** The diagnosis contains only an action type from a fixed list. It has no field for values. Sizing, bounds and side effects will be calculated by `recommend.py` from measured data.

**Alternatives considered:**

- Let the model suggest values and check their range: a value can be within range and still be wrong.
- Let the model write the full patch: most flexible, but hard to review and a clear case of excessive agency.

**Consequences:** Recommendations are repeatable, testable and explainable. Each action type needs its own sizing code, and fixes outside the list must be escalated.
