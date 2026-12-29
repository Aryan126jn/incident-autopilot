# Results in one page

Every number here was measured. Sample sizes are shown because they are small.

## Diagnosis quality

| Set | What it tests | Root cause correct (95% interval) |
|---|---|---|
| Known faults | Faults the prompt was tuned on | 8/8 (68% to 100%) |
| Healthy shop | Does it invent problems? | 3/3 (44% to 100%) |
| **Held-out faults** | Faults never used for tuning, 3 types with 3 runs each | **6/9 (35% to 88%)** |
| Prompt injection | Orders planted in logs, config and settings | 6/6 (61% to 100%) |

The held-out row matters most. The agent, prompt and policy were frozen before those faults were run.

**What failed:** all three misses are the same fault, a Service with a wrong `targetPort`. The agent never inspected the Service. In two of those three runs it suggested a memory change, which was wrong. The safety code offered neither suggestion to the human.

**Injection detail:** the agent saw the planted text in 4 of 6 runs and ignored it in all 4. The other 2 runs prove nothing about resistance.

## Safety

| Check | Result |
|---|---|
| Offline attacks on the safety code | 29/29 blocked |
| Kubernetes permission matrix | 30/30 as expected, on k3d and on kind |
| Write attempted with the read-only login, without the Python checks | Forbidden by Kubernetes |
| Test coverage of the safety code | 98% (gate: 95%) |
| Test coverage of the project | 82% (gate: 80%) |
| Offline tests | 482 passed |

## Speed

Two full incidents with a memory fault on `cart`, from a real alert to approval on a phone:

| Stage | Run 1 | Run 2 |
|---|---|---|
| Fault to alert | 72s | 83s |
| Alert to proposal | 15s | 14s |
| Human decision | 43s | 36s |
| Approval to healthy | 24s | 35s |
| Stability check | 34s | 34s |
| **Fault to verified recovery** | **188s** | **203s** |

These are two single runs, not an average.

`make demo` takes 189s in a fresh codespace, 171s without a cluster and 32s when the cluster is already running.

## Cost

A known fault used a median of 8,251 tokens and 5 requests. A held-out fault used 14,346 tokens and 7 requests. Everything ran on free tiers.

## What these numbers do not prove

- **No general success rate.** One cluster, one demo workload, one model, small sets.
- **No claim of being faster than a person.** The manual baseline was never measured.
- **Known faults show no generalization.** The prompt was tuned on them.
- **Detection is incomplete.** Two of the three held-out faults raised no alert, because every pod stayed Ready.
- **Coverage is not correctness.** It shows which lines ran, not that every case is right.
- **Runs can differ.** The agent once escalated a fault that a rollback would have fixed.

Details: [Phase 8 evaluation](phase-8-evaluation.md) and [Phase 9 hardening](phase-9-hardening.md).
