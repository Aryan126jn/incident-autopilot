# Phase 4 results: remediation

Date: 2026-12-26. Cluster: k3d, single node, namespace `shop`.

## Live runs
| # | Fault | Diagnosis | Result |
|---|---|---|---|
| 1 | bad image tag on cart | LLM, correct | rollback approved, healthy after 11s |
| 2 | wrong Service selector on auth | LLM, correct | escalated, no fix offered |
| 3 | bad start command on auth | LLM, correct | correct rollback proposed, rejected on purpose, nothing changed |
| 4 | memory limit too low on payments | written by hand | 9999Mi refused, 128Mi approved, healthy after 28s |
| 5 | CPU request too high on payments | written by hand | 1900m to 50m approved, healthy after 16s |

Runs 1 to 3 used random faults and 10,092, 16,016 and 13,460 tokens. Times count from the start of verification. A successful check takes 30 seconds longer, because the service must stay healthy.

## Tests
`make test`: 191 passed in 2.7 seconds, with no cluster and no LLM.

## Problems found and fixed during live runs
- A service with ready pods but no endpoints was rated SEV4. It is now SEV1.
- A rollback claimed that all pods restart. It now counts only the pods that are replaced.

## Limits of this evidence
- Five runs is a small sample.
- Runs 4 and 5 used faults made by hand and handwritten diagnoses, so they test the fix path, not the LLM.
- No live run has failed verification; that case is covered by tests only.
