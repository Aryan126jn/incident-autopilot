# Phase 9: Hardening results

Measured on 2026-12-29. The evaluation numbers of Phase 8 belong to commit 892274a. The nine frozen files did not change since then (`make freeze-check`).

## Permissions

`make rbac-check`: 30 of 30 checks as expected, on k3d and on kind.

- **Same answers:** the 7 read-only tools gave the same output under both logins, 39 calls, on the healthy shop and with a fault.
- **Bypass test:** the real write path was started with the READER login and without any Python check. Kubernetes answered Forbidden.
- **Real fixes:** a memory change and a rollback worked from start to finish with the new logins.

## Tests

| Check | Result |
|---|---|
| Offline tests | 482 passed |
| Coverage of the safety code (lines and branches) | 98%, gate 95% |
| Coverage of the project | 82%, gate 80% |
| Alert rules (`promtool test rules`) | 3 alerts, 6 scenarios, passed |
| Smoke tests on a real cluster | 6 passed |
| CI on GitHub | [passed](https://github.com/Aryan126jn/incident-autopilot/actions/runs/52493191501) |
| Smoke on GitHub | [passed](https://github.com/Aryan126jn/incident-autopilot/actions/runs/52493191503) |

## Start time of `make demo`

| Part | Cluster already running | No cluster, no images | Fresh codespace |
|---|---|---|---|
| Secrets, Docker, memory | 1s | 0s | 1s |
| Cluster | 1s | 60s | 79s |
| Shop | 2s | 15s | 13s |
| Monitoring | 6s | 83s | 82s |
| Identities | 1s | 1s | 1s |
| Allow and deny matrix | 2s | 2s | 3s |
| Clean pods and events | 15s | 6s | 6s |
| Receiver and Telegram bot | 4s | 4s | 4s |
| Metrics present, no alerts | 0s | 0s | 0s |
| **Total** | **32s** | **171s** | **189s** |

The limit is 300s. Creating the codespace took about 3 more minutes. Nothing had to be done by hand.

## Two live incidents in the fresh codespace

| | Bad start command (auth) | Memory limit too low (cart) |
|---|---|---|
| Root cause correct | Yes | Yes |
| Agent's action | Escalate | Raise the memory limit |
| Fault to alert | 72s | 83s |
| Alert to proposal | 21s | 14s |
| Approval to healthy | No fix offered | 35s |
| Fault to verified recovery | Not applicable | 203s, including 36s for the person |
| LLM use | 5 requests, 9,633 tokens | 4 requests, 6,645 tokens |

These are single runs, not averages. The second fault was chosen because the agent had handled it well before.

**Finding:** for the bad start command, a rollback would have worked. The agent recommended one for this fault earlier, but escalated this time. The same model can choose differently between runs. This was the safe direction, and the frozen agent was not changed.

In the second incident the approver typed `128`, which was refused because the unit was missing. `128Mi` was accepted after the same checks.

One more incident ran in replay mode without the LLM. It recovered 13s after approval.

## Problems found on the way

| Problem | Found by | Fix |
|---|---|---|
| `core/recommend.py` read nodes with the READER login | First real fix under RBAC. No fix was offered, nothing changed | PLANNER login |
| `core/duration.py` had the same mistake | The new guard test | PLANNER login |
| The permission check needed metrics-server | First smoke run on kind | Ask with a SubjectAccessReview |

## Limits

- The login files are on one machine. Whoever controls it has all three.
- The demo was measured once in a fresh codespace. Download speed can differ.
- Known detection gap: a wrong `targetPort` raises no alert. A rule test documents it.
