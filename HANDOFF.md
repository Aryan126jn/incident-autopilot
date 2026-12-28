# Phase 8 handoff (temporary, deleted at the end of the phase)

- Order: build first, learning last. Full 35 runs, Groq only, fallback off for scored runs.
- Mon 28 Dec: build, freeze, offline attacks, control 3, dev round 1 (8). Dev round 2 only if tokens remain.
- Tue 29 Dec: held-out 3x3, injection 3x2, smoke 1, results, docs, notes, report.
- Provider errors are logged and rerun, never scored. Wrong answers are never rerun.
- Build clock started Mon 14:35 IST.

## Steps
- [x] 1 Preflight: 354 tests pass, cluster healthy
- [x] 2 Peak-based memory sizing: live 112Mi three times in a row
- [x] 3 Freeze: tag eval-freeze. NEVER edit the files listed in eval/freeze.json
- [x] 4+5 Scenarios and held-out faults 9-11 (smoke-tested without the agent)
- [x] 6 eval.py runner and core/scoring.py; injections 12-14 in chaos.py
- [x] 7 Offline attacks (make attacks): 29, all blocked
- [ ] 8 Runs: control 3, dev round 1 (make eval SET=... to resume)
