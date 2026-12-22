# ADR 0006: Retry and provider fallback

Status: Accepted (2026-12-23)

**Context:** free tiers have low limits, and a demo must survive one provider failing.

**Decision:** retry only 429, 5xx, timeouts and connection errors. Make at most three attempts,
with exponential backoff and jitter. Then use the next provider.

**Alternatives considered:** the library's hidden retries, fixed delays, or a single provider.

**Consequences:** one outage does not stop an investigation, but a hanging provider can delay
fallback by about 90 seconds.
