# Audit log

**File:** `core/audit.py`, writing to `.state/audit.jsonl` (not in Git)

## What it does
Writes one JSON line per event, so that every incident can be reconstructed later.

| Field | Meaning |
|---|---|
| `time` | UTC, ISO 8601 with milliseconds |
| `incident_id` | the same for all events of one run |
| `event` | see below |
| `actor` | `agent`, `human` or `code` |
| `details` | depends on the event |

**Events:** `incident_opened`, `tool_call`, `diagnosis`, `proposal`, `approval`, `policy_decision`, `execution`, `verification`, `blocked`, `incident_closed`

## Key code
- `AuditLog(incident_id).record(event, actor, **details)` adds a line. Unknown events or actors are refused.
- `clean()` removes the values of secret environment variables and of fields with secret-like names, and shortens text over 500 characters.
- `run_agent()` has an `on_tool_call` hook, which triage uses to log every tool call. A request for a tool that does not exist is logged as `blocked`.
- Tool output is not logged, because it can hold private settings.

## Failure modes
| Problem | Result |
|---|---|
| File cannot be written | the error stops the program, so no change is made without a record |
| Codespace deleted | the log is lost |

## Limits
The code only ever adds lines, but the file is not tamper-proof: anyone with access to the machine can edit it.
