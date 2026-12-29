# Self-assessment

An honest opinion of this project as portfolio work, not a measurement.

| Area | Score | Why | What would raise it |
|---|---|---|---|
| Problem-solving | 8/10 | The LLM is treated as unreliable, and plain code and Kubernetes limit it. The evaluation used held-out faults and published the misses | Fix the missed Service fault, then prove it on new held-out faults |
| Practicality | 6/10 | The full path works, from alert to verified fix. It has only run on a demo cluster with one simple workload | Request-based probes, separate machines for the logins, a real workload |
| Impressiveness for about 1.5 years of experience | 8/10 | Few portfolio projects have an evaluation, least-privilege identities, tested alert rules and a one-command demo | Real users, or feedback from an on-call team |

## Strongest parts

- The agent suggested wrong fixes on a held-out fault, and none reached the human.
- The first smoke run on a second Kubernetes distribution failed and exposed a hidden assumption in a check.
- Kubernetes permissions stopped two of our own coding mistakes. Nothing was changed.

## Weakest parts

- The evaluation is small.
- Detection watches Kubernetes state, not real user requests.
- A medium-confidence answer can still lead to a fix proposal.
- It has never handled a real incident.
