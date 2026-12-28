# Scribe

## What it does

Turns the audit log of one incident into a blameless postmortem in Markdown. Every fact comes from plain code. No LLM is called.

- Automatic: the receiver writes a report when an incident closes, and rewrites it if the alert ends later.
- On demand: `make postmortem LATEST=1`, `ALL=1` or `INCIDENT=<id>`. Optional: `IMPACT_START=<ISO time with zone>` and `OUT=<folder>`.

Reports go to `.state/postmortems/`, which is not in Git. Two reviewed samples are in `docs/postmortems/`.

## How it works

1. `load_incident()` reads the events of one incident, skips and counts unusable lines, and sorts by time.
2. `find_outcome()` maps the closing event to one of the known outcomes.
3. `find_times()` collects the moments, and `metric_rows()` turns them into stages.
4. `render()` builds the sections. The same input always gives the same text.
5. `write_atomically()` writes a temporary file and swaps it in.

| Section | Source |
|---|---|
| Summary, root cause | diagnosis |
| Impact, severity, resolution | proposal, approval, execution, verification |
| Detection | alert_received |
| Timeline | all events, with tool calls collapsed into one line |
| Trigger | evidence that mentions a recent change, or "not determined" |
| Action items, lessons | fixed templates and rules |

## Key code

- `seconds()` returns None for a missing or negative time, so nothing is guessed.
- `find_healthy()` is the end of the check minus the time the service was already stable.
- `find_fault_start()` reads only the time of a fault from the test harness log, never the cause.
- `safe_text()` hides private values, then shortens, then escapes. This order matters: a secret that was cut in half would no longer be recognised.
- `is_incident_id()` uses `fullmatch`, so an id can never contain a path.
- `Receiver.write_report()` runs after the incident is closed and turns any error into an audit event.

## Failure modes

| Problem | What happens |
|---|---|
| Broken or unknown log lines | Skipped, and the number is shown in the report |
| Fault start not known | MTTD and MTTR say "unknown" |
| Clock mismatch | "unknown (clock mismatch)", never a negative time |
| Incident without a diagnosis or proposal | No report, with a note on the command line |
| The Scribe crashes | `postmortem_failed` in the audit log, the incident is not affected |
| Receiver stopped while a report is due | The report is missing until `make postmortem ALL=1` |
| Report edited by hand, then generated again | The edits are lost, so copy a report before editing it |
| Private value in an unknown format | It may pass the scrubbing, so a person reads a report before it is published |
