# 0022: Recovery means staying healthy, not a finished command

## Context
A rollout can finish and still crash seconds later, or run without receiving traffic.

## Decision
Require a finished rollout, ready replicas, no restarts, the expected endpoints and, for memory fixes, usage below the limit, all for 30 seconds in a row. On failure, report and stop.

## Alternatives considered
- **`kubectl rollout status` only:** misses later crashes and missing endpoints.
- **Ask the LLM:** not repeatable for a yes/no question.
- **Automatic rollback on failure:** a second unapproved change, and the old state was broken too.

## Consequences
- A fix takes at least 30 seconds to confirm.
- A slow memory leak can still appear after the check.
