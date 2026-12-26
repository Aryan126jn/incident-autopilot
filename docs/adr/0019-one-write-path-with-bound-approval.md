# 0019: One write path, with approval tied to the exact action

## Context
Human approval is weak if the approved change can differ from the executed one, be reused, or be acted on much later (time-of-check to time-of-use).

## Decision
All writes pass `execute()`. An approval holds the hash of the exact action, expires after 10 minutes and works once. `execute()` reads the cluster again, runs the policy again and does a server-side dry run before writing.

This follows change-management practice and addresses OWASP LLM06:2025 Excessive Agency.

## Alternatives considered
- **A yes/no flag:** says nothing about what was approved.
- **Automatic fixes for small changes:** faster, but not justified without a track record.
- **Signed approvals:** useful across several processes; not needed inside one.

## Consequences
- A change in the cluster after the proposal cancels the fix, and the flow must be run again.
- Approvals are lost on restart, which is the safe direction.
- About a second remains between the last check and the write.
