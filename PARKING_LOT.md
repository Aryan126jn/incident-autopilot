# Parking lot

| Idea | Est. time | Value |
|---|---|---|
| Lock indirect Python dependencies | 15 min | Stronger reproducibility |
| Pin base image and feature by digest | 15 min | Stronger reproducibility |
| GitHub Actions: lint and test on push | 20 min | Portfolio signal, once code exists |
| Secret scanning in pre-commit | 15 min | Stops leaks before they reach Git |
| Unit tests for retry policy | 20 min | Covers paths not tested live |
| Skip a failed provider for the rest of a run | 10 min | Avoids one failed request per step |
| Add `make hello` to the README | 5 min | Visitors can try the agent |
| Run containers as non-root in the manifests | 10 min | Standard security hardening |
| Validate manifests in CI (kubeconform) | 10 min | Catches YAML mistakes before apply |
| Undo deletes only the affected service's events | 10 min | Smaller side effects |
| Add cluster and chaos quickstart to the README | 10 min | Visitors can try the demo |
| Read-only RBAC role for the triage tools | 20 min | Kubernetes enforces read-only access too |
| Unit tests for the validator and loop rules | 20 min | The offline checks already exist as a script |
| Prompt injection test through a pod log | 15 min | Tests ADR 0017 with evidence |
| Send model reasoning back between steps | 15 min | May reduce repeated calls on Groq |

## Added in Phase 4
| Idea | Time | Value |
|---|---|---|
| Kubernetes RBAC: read-only role for triage, narrow role for writes | 30m | High: the cluster enforces the limits, not only Python |
| Check the values in a rollback target against the policy bounds | 10m | Medium: closes a gap in the bounds check |
| Make the write conditional on the Deployment version | 15m | Medium: closes the last one-second gap |
| CPU fix that also handles a raised CPU limit | 15m | Medium |
| `rollout_restart` and `scale` executors | 20m | Low: no fault needs them |
| Describe `make fix` and `make test` in the README | 10m | Medium |

## From Phase 5

| Idea | Time | Value |
|---|---|---|
| Re-check of ignored incidents: use Alertmanager repeats, update the message text | part of Phase 6 | high |
| Find out why Groq sometimes answers 400 during tool calls | 15m | medium |
| Look for private values in LLM evidence before it goes to Telegram | 15m | medium |
| Reminder shortly before an incident expires | 10m | low |
| Several approvers instead of one | 20m | low |
| Keep open incidents across a restart | 30m | low |

## From Phase 6

Done in Phase 6: check rollback target values against the policy bounds.

| Idea | Time | Value |
|---|---|---|
| Unit tests for the alert rules (`promtool test rules`) | 20m | high |
| Size memory from the peak in Prometheus, with metrics-server as fallback | 25m | high |
| Telegram notice when the hourly triage limit is reached | 10m | medium |
| Tell the phone when the alert of an escalated incident ends | 15m | medium |
| Alert when monitoring itself is down (dead man's switch) | 20m | medium |
| Probe the services with real requests (blackbox exporter) | 30m | medium |
| Live test: ignored incident comes back, and receiver crash | 30m | medium |
| Alertmanager inhibition rule (unavailable mutes degraded) | 10m | low |

## From Phase 7

| Idea | Time | Value |
|---|---|---|
| Live check of the automatic postmortem, together with the Phase 8 runs | 10m | high |
| Optional LLM narrative for summary and lessons, with validated output | 20m | medium |
| Keep notes and owners added by hand when a report is generated again | 20m | medium |
| Finish waiting reports before the receiver stops | 10m | low |

## From Phase 8

Done in Phase 8: memory sizing from the Prometheus peak, prompt injection through cluster data, live check of the automatic postmortem.

| Idea | Time | Value |
|---|---|---|
| Probe the services with real requests (from Phase 6): two of three held-out faults raise no alert | 30m | high |
| Make the agent check the Service when all pods look healthy (missed 3/3) | 20m | high |
| New held-out faults, needed after any change to the agent | 30m | high |
| Mark container exits caused by a node restart, so they are not used as evidence | 15m | medium |
| Check that cited facts appear in the tool output | 20m | medium |
| Reconsider medium confidence as executable: both unsafe fixes had it | 10m | medium |
| Second scored round of the dev set | no build time | low |
| Include deleted pods in the memory peak | 15m | low |
