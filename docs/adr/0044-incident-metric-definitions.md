# 0044. Metric definitions and the source of the impact start

## Context

The R in MTTR can mean repair, recover or resolve. An alert starts firing 72-83 seconds after the fault, so its start time is not the start of the impact.

## Decision

- MTTD: fault start to alert firing.
- MTTR: fault start to verified recovery.
- Detection to recovery is always shown too, because it needs no fault start.
- Diagnosis, human decision, fix and stability check are separate stages.
- The fault start comes from the command line or the test harness log, and the report names the source. The harness is used for this time only, never for the cause. Otherwise it is "unknown".

## Alternatives considered

- Use the alert time as impact start: simple, but it hides the detection time.
- Stop MTTR when the service is first healthy: faster numbers, but not yet verified.

## Consequences

Numbers can be checked against the log. Outside a test, the impact start needs a person or another data source.
