# 0045. Postmortem storage and failure isolation

## Context

A report is a derived view of the audit log. Writing it must never slow down or break the handling of an incident.

## Decision

The receiver writes the report in the background after the incident is closed. Any error becomes a `postmortem_failed` event. Reports stay out of Git, and only reviewed samples are committed.

## Alternatives considered

- Write it before closing the incident: a bug in the report could block the incident.
- Commit every report: private values could be published without a review.

## Consequences

A report can be missing after a crash, but it can always be generated again. Generating again overwrites edits made by hand.
