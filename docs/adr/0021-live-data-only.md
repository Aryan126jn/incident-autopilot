# 0021: Decide from live cluster data only

## Context
`.state/` holds a snapshot of the healthy shop, used to undo test faults. Real incidents have no such answer key. The diagnosis also comes from an LLM and may be wrong or outdated.

## Decision
Sizing and safety checks read only the live cluster, never `.state/`. The service, action and problem in the diagnosis are checked again against live data. This addresses OWASP LLM05:2025 Improper Output Handling.

## Alternatives considered
- **Restore the snapshot values:** always correct in the demo, but it would prove nothing.
- **Trust a validated diagnosis:** validation checks its form, not whether it is still true.

## Consequences
- An old diagnosis replayed on a healthy shop offers no fix.
- Some solvable cases are escalated because the live evidence is unclear.
- A test checks that the sizing code does not mention `.state`.
