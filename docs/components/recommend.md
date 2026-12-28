# Recommendation engine

**Files:** `core/recommend.py`, `core/live_state.py`

## What it does
Turns a diagnosis into a proposal: the exact change, a safe range, side effects, what happens if it is ignored, and how to go back. The LLM is not used here. All numbers come from the live cluster, never from `.state/`.

## How it works
1. Checks that the service named by the LLM exists as a Deployment in `shop`.
2. Works out severity from replicas that are ready and reachable through the Service.
3. For `set_resources`, finds the field from live pods: a container OOMKilled in the last 30 minutes means the memory limit; an unscheduled pod with "Insufficient cpu" means the CPU request.
4. Calculates the value, or offers no fix if it cannot do so safely.

## Sizing
| Value | Memory limit | CPU request |
|---|---|---|
| Recommended | highest observed use of a healthy replica + 50%, rounded up to 16Mi | the larger of current use + 50% and the request of a healthy replica |
| Minimum safe | same use + 20%, never below the memory request | current use + 20%, never below 25m |
| Maximum | 512Mi (policy) | the lowest of 500m, the CPU limit and a fair share of the free node CPU |

Example: a peak of 68Mi, +50% is 102Mi, rounded up to 112Mi.

Observed memory use is the peak of the last 30 minutes from Prometheus (`memory_peak()`), read through the Kubernetes API. With less than 10 minutes of data, or without Prometheus, it is the current use from metrics-server. The formula shown to the approver names the source. See ADR 0047.

For `rollout_undo` the value is the newest revision before the current one, shown with every setting that would change.

## No fix is offered when
- the diagnosis is `escalate`, `none` or low confidence;
- the service does not exist, or has several containers;
- live pods show no matching problem, or more than one;
- no healthy replica has usage data;
- the suggested value would not explain the problem;
- there is no earlier revision.

## Key code
- `recommend(diagnosis, policy, custom="")` returns a `Recommendation`. With a custom value, all side effects are calculated again.
- `check_custom_value()` accepts `Mi`/`Gi` for memory and `m`/cores for CPU, inside the safe range only. `128` is refused because Kubernetes would read it as bytes.

## Limits
- A memory peak older than 30 minutes is not seen. In the fallback, results can vary a little between runs.
- The CPU fix changes the request only. If a bad release also raised the limit, the limit stays raised.
- Kubernetes does not record whether an earlier revision was healthy, and the values in it are not checked against the policy bounds.
- CPU sizing supports a single-node cluster.
- How long the problem has been happening is not known until alerts exist (Phase 6).
