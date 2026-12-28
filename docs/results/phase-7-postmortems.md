# Phase 7 results: postmortems

Generated from the audit log of the four live incidents of Phase 6. No LLM request was used.

| Incident | Service | Outcome | Detection | Diagnosis | Human decision | Fix | Stability check | Total |
|---|---|---|---|---|---|---|---|---|
| inc-20261228-071654-ccb4 | payments | escalated | 79s | 13s | not applicable | not applicable | not applicable | not recorded |
| inc-20261228-072109-f698 | cart | fixed and verified | 77s | 21s | 9s | 24s | 34s | 165s |
| inc-20261228-072839-a1f0 | auth | fixed and verified | 83s | 15s | 9s | 18s | 34s | 160s |
| inc-20261228-073224-4e1d | payments | escalated | 72s | 18s | not applicable | not applicable | not applicable | not recorded |

Alert duration of the two escalated incidents: 135s and 60s. A person repaired both by hand.

## Definitions

- Detection (MTTD): fault start to alert firing.
- Diagnosis: alert firing to proposal.
- Human decision: proposal to approval.
- Fix: approval to healthy.
- Stability check: healthy to verified.
- Total (MTTR, time to recover): fault start to verified recovery.

## What this shows

Detection was the longest stage in all four incidents. The agent was not the slow part.

## Limits

- Four incidents are single measurements, not statistics, so no average is given.
- The fault start comes from the test harness. A real incident would not have it.
- The approver was waiting for the message, so 9s is a best case.
- There is no manual baseline, so no comparison with a person is possible.
- Times are rounded. The auth total was 159s in the Phase 6 notes.
- Automatic generation is covered by tests with a fake phone and cluster, not yet by a live alert.

## Tests

`make test`: 354 passed, 52 of them new. `make lint`: clean.
