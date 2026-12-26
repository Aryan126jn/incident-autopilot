# Checkpoint B: break, phone, decide, verified

Run on 2026-12-26 with the real cluster and a real phone.

| Case | Fault | Diagnosis from | Decision | Result |
|---|---|---|---|---|
| Escalation | Missing secret, auth (chaos.py) | Live LLM | None offered | No fix button, nothing changed |
| No fault | None | Live LLM | None offered | "No fault found" |
| Reject | Memory limit 48Mi, payments | Saved file | Reject | Generation 21 before and after |
| Custom value | Memory limit 48Mi, payments | Saved file | 9999Mi, then 128Mi | 9999Mi refused, 128Mi confirmed, recovered 24s after approval |
| Apply | Image tag that does not exist, cart | Live LLM | Apply | Rolled back to revision 8, recovered 13s after approval |
| Expiry | Memory limit 48Mi, payments | Saved file | None for 10 min | Buttons removed, nothing changed |

Recovery time counts from the approval, not from the start of the fault. It does
not include the 30 seconds of watching that confirm the service stays healthy.

## LLM use

| Run | Requests | Tokens | Seconds | Providers |
|---|---|---|---|---|
| Missing secret | 3 | 5,239 | 4 | Groq, Gemini |
| No fault | 5 | 9,281 | 9 | Groq, Gemini |
| Wrong image tag | 4 | 7,176 | 3 | Groq |
| Total | 12 | 21,696 | | |

Groq returned two 429 (rate limit) and two 400 errors. Gemini took over each time.

## Limits of this test

- The payments and cart faults were made with kubectl, and the operator knew them.
- The memory diagnosis was written by hand. A memory fix with a live LLM
  diagnosis was not tested.
- Attacks (strangers, forged buttons, double taps, bad values) were tested with
  a fake Telegram in pytest: 256 tests pass, 65 of them new in this phase.
