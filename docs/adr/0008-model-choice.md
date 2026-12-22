# ADR 0008: Primary and fallback models

Status: Accepted (2026-12-23)

**Context:** models must be free to use, support tool calling and answer quickly.

**Decision:** `openai/gpt-oss-120b` on Groq, with `gemini-3.5-flash-lite` as the fallback.

**Evidence (one small request each):**

| Model | Time |
|---|---|
| openai/gpt-oss-120b | 0.7s |
| gemini-3.5-flash-lite | 2.4s |
| gemini-3.8-flash | 82.2s, after an earlier 30s timeout |

**Alternatives considered:** `gemini-3.8-flash` is stronger but was too slow in both tests.

**Consequences:** fallback answers may be weaker. The sample is tiny, so test again later.
