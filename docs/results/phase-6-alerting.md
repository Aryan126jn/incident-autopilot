# Phase 6 results: alerting

Date: 2026-12-28. All times are UTC. No investigate command was typed in any run.

## Live runs, from fault to phone

| Fault | Service | Fault start | Alert fired | Detection | Sent | Alert to phone | Decision | Recovery verified | Alert ended | Outcome |
|---|---|---|---|---|---|---|---|---|---|---|
| Missing ConfigMap key | payments | 07:15:25 | 07:16:44 | 79s | 07:16:56 | 13s | none | fixed by hand | 07:18:59 | escalated |
| Memory limit too low | cart | 07:19:42 | 07:20:59 | 77s | 07:21:19 | 21s | approved 07:21:29 | 07:22:27 | 07:21:44 | resolved |
| CPU request too high, pod Pending | auth | 07:27:06 | 07:28:29 | 83s | 07:28:44 | 15s | approved 07:28:53 | 07:29:45 | 07:29:29 | resolved |
| Service selects no pods | payments | 07:31:02 | 07:32:14 | 72s | 07:32:31 | 18s | none | fixed by hand | 07:33:14 | escalated |

- The first two faults were chosen at random by chaos.py. The last two were injected by hand.
- The root cause was correct in all four runs.
- The policy allows only resource changes and rollbacks, so the two escalations are the
  expected result.
- "Sent" is the time of the proposal in the audit log, just before the message is sent.
- Recovery is verified after 30 healthy seconds, so it is later than the end of the alert.
- About 60s of the detection time is the `for: 1m` of the rule.

## Deduplication in the live runs

- cart: a repeated alert during the running fix was ignored.
- payments: a repeated alert after the escalation was ignored during the quiet period.

## Free tests without the LLM

- All three rules fired 70s after the faults and ended after the repair.
- Webhook 85s after the fault with a correct token, resolved message 41s after the repair.
- Made-up alerts: wrong token refused, wrong namespace and service name ignored, duplicate
  ignored, resolved alert closed the incident, a repeat after Reject stayed quiet.
- `make test`: 302 passed. `make lint`: clean.

## Cost

- LLM: 4 runs, 17 requests, 29,701 tokens. Groq gave two 429 errors and one 400 error.
  Gemini took over one step.
- Memory: 4,091 MB available before the install, 4,070 MB after the last run. The
  monitoring pods used about 78Mi after the install.

## Found and fixed

The bot offered a rollback to a revision with a 48Mi memory limit, below the policy minimum
of 64Mi. Rollback targets are now checked (ADR 0041).

## Not tested live

- An ignored incident that expires and comes back. Automated tests cover the quiet period
  and the reopening after a rejection.
- A receiver crash with an open incident.
- A real alert that ends while the incident waits (tested with a made-up alert only).
