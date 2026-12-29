# 0051. A resumable runner with guaranteed cleanup

## Context

The free quota allows only part of the runs per day, and every run breaks a real service.

## Decision

- Each run is one JSON line, forced to disk. The same command skips scored runs and continues.
- LLM calls are paced to 8,000 tokens per minute. A long wait requested by the provider ends the session.
- A provider error is logged and rerun, never scored. A wrong answer is never rerun.
- The fault is undone in a `finally` block that ignores Ctrl+C. The next start repairs anything left behind.
- The evaluation has its own audit log, and it refuses to run while the receiver is up.

## Alternatives considered

- **One long session:** simple, but one error loses everything.
- **A fixed pause between runs:** simple, but too slow or too fast.
- **Score provider errors as failures:** stricter, but measures the provider instead of the agent. They are reported separately.

## Consequences

- Runs are spread over days without losing results.
- The quota counter assumes a gradual refill. The response headers show this for requests. For tokens, about 246,000 were used within 24 hours without reaching the 200,000 limit, which fits a gradual refill.
