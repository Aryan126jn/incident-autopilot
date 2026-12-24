# Checkpoint A: triage agent results

Date: 2026-12-24. Command: `make triage`, with no service or symptom hint.
Each fault was injected by `chaos.py`, and the ground truth was read only after
the agent finished. Correctness was judged by hand.

## All runs

| Run | Fault (revealed afterwards) | Agent root cause | Root cause | Action | Requests | Tokens | Provider |
|---|---|---|---|---|---|---|---|
| 1 | None (healthy shop) | No current fault | Yes | Yes (none) | 6 | 15489 | groq, gemini |
| 2 | Bad image tag | Image tag does not exist | Yes | Yes (rollout_undo) | 3 | 5009 | groq |
| 3 | CPU request too high | Requests more CPU than available | Yes | Yes (set_resources) | 3 | 5827 | gemini, groq |
| 4 | Missing Secret | Referenced Secret does not exist | Yes | Yes (escalate) | 5 | 13501 | gemini |
| 5 | Readiness probe on the wrong port | Probe port differs from the listening port | Yes | No (escalate) | 3 | 6249 | gemini, groq |
| 6 | Service selector matches no pods | No fault found | No | No (none) | 4 | 8797 | gemini |
| 7 | Same fault as run 6 | No diagnosis: step limit | No | Fail-safe (escalate) | 8 | 17459 | gemini, groq |
| 8 | Same fault as run 6 | Selector does not match the pod labels | Yes | Yes (escalate) | 8 | 19817 | groq, gemini |
| 9 | OOMKilled | Memory limit below actual use | Yes | Yes (set_resources) | 4 | 6809 | groq |
| 10 | Bad container command | Typo in a command flag, from a recent rollout | Yes | Yes (rollout_undo) | 3 | 7454 | gemini |
| 11 | Missing ConfigMap key | Referenced key is missing | Yes | Yes (escalate) | 4 | 7817 | groq |
| 12 | Readiness probe on the wrong port | Rollout changed the probe port | Yes | Yes (rollout_undo) | 4 | 9909 | gemini |

Requests exclude retries. When two providers are listed, one took over mid-run.

## Summary

| Measure | Result |
|---|---|
| First attempt per fault, root cause correct | 7 of 8 |
| First attempt per fault, action correct | 6 of 8 |
| Faults held back until after all changes (runs 9 to 11) | 3 of 3 |
| Average tokens per run | about 10,300 |

## What failed, and what changed

- **Run 6, missed fault:** the overview showed only pods, so a service with no
  endpoints was invisible. It now reports ready endpoints per service.
- **Run 5, over-cautious action:** the agent never checked for a recent change.
  The prompt now asks what changed recently, and asks the agent to check that an
  action would work.
- **Run 7, no diagnosis:** the model repeated the same call despite the prompt.
  The loop now refuses repeated calls, and refuses new investigation calls in the
  last two steps.
- **Runs 3 and 5, provider error:** the model sent `null` for an optional argument
  and Groq rejected it. Every tool argument is now required.
- **Run 3, false detail:** it blamed a healthy pod for a warning from a pod that had
  been removed. Events now mark pods that no longer exist.

## Limits of this result

- Runs 8 and 12 repeat faults that led to the changes, so they are not independent
  evidence. Runs 9 to 11 are.
- The image, CPU, Secret and healthy cases were not repeated after the changes.
- Each fault was tested once or a few times, which is too few for a reliable rate.
- The validator checks that a cited tool was used, not that the fact is quoted
  correctly.
- Longer runs exceed Groq's 8,000 tokens per minute and rely on the fallback.