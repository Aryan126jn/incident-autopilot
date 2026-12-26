# 0023: Append-only JSON lines as the audit log

## Context
Changes must be traceable, and the postmortem and recovery times (Phase 7) need reliable data.

## Decision
Write one JSON object per line with a UTC time, incident id, event, actor and details. Remove secrets, do not log tool output, and stop if the log cannot be written.

## Alternatives considered
- **Plain text logs:** hard to process.
- **A database:** more to run, with no benefit at this size.
- **Kubernetes audit logs:** show API calls, but not the diagnosis or the approval.

## Consequences
- Easy to read, filter and test.
- Not tamper-proof. Production would send it to separate, write-once storage.
