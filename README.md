# Incident Autopilot

[![CI](https://github.com/Aryan126jn/incident-autopilot/actions/workflows/ci.yml/badge.svg)](https://github.com/Aryan126jn/incident-autopilot/actions/workflows/ci.yml)
[![Smoke](https://github.com/Aryan126jn/incident-autopilot/actions/workflows/smoke.yml/badge.svg)](https://github.com/Aryan126jn/incident-autopilot/actions/workflows/smoke.yml)

**An alert tells you that something broke. Someone still has to find out why.**

Incident Autopilot investigates Kubernetes incidents with an AI agent that uses read-only tools. It sends the root cause, the evidence and a sized fix to Telegram. Nothing changes until a human approves and the policy code agrees. Then plain code verifies the recovery and writes a blameless postmortem.

**Measured:** correct root cause on 8/8 known faults and **6/9 on faults it had never seen**. It suggested a wrong fix in two runs, and the safety code offered neither. [Results in one page](docs/results/README.md)

<p align="center">
  <img src="docs/images/demo.gif" width="460" alt="A memory fault is diagnosed, a value without a unit is refused, and the confirmed fix is verified">
</p>
<p align="center"><em>A real run, sped up, with the waiting cut out.</em><br><a href="https://github.com/Aryan126jn/incident-autopilot/releases/download/v1.0.0/incident-autopilot-demo.mp4">Download the 2-minute video</a></p>

<details>
<summary>Read the full proposal</summary>

![Telegram proposal with root cause, evidence, proposed change, side effects and buttons](docs/images/proposal.png)

</details>

## How it works

```mermaid
flowchart TD
    A["A service breaks"] --> B["Prometheus and Alertmanager"]
    B --> C["Receiver"]
    C --> D["Triage agent: LLM with read-only tools"]
    D --> E["Recommendation: plain code sizes the fix"]
    E --> F["Telegram: a human decides"]
    F -->|Reject or 10 min expiry| G["No change"]
    F -->|Approve or custom value| H["Policy check"]
    H -->|Refused| G
    H -->|Allowed| I["Write tool"]
    I --> J["Verifier: healthy and stable?"]
    J --> K["Postmortem from the audit log"]
```

1. An alert describes a symptom. It never names a cause.
2. The agent looks at pods, events, logs, metrics and rollout history, in at most 8 steps.
3. It returns a root cause, evidence, a confidence level and a **type** of action.
4. Plain code calculates the value, the safe range and the side effects.
5. The human applies it, enters a custom value, asks for details or rejects it.

If the right answer is "a person must decide", for example for a missing Secret, it escalates and offers no fix.

## Safety design

The LLM is treated as useful but unreliable. Each layer assumes that the one before it can fail.

| Layer | What it does | Why |
|---|---|---|
| Limited output | The LLM picks an action type, never a value or a command | [ADR 0016](docs/adr/0016-model-proposes-code-sizes.md) |
| Untrusted input | Logs and cluster text are data, not orders | [ADR 0017](docs/adr/0017-tool-output-is-untrusted.md) |
| Policy as code | Denied unless allowed, with value bounds | [ADR 0018](docs/adr/0018-policy-as-yaml-in-python.md) |
| Bound approval | One approval fits one exact action | [ADR 0019](docs/adr/0019-one-write-path-with-bound-approval.md) |
| Kubernetes RBAC | Three identities, enforced by the cluster | [ADR 0054](docs/adr/0054-three-least-privilege-identities.md) |
| Verification | Recovery means staying healthy | [ADR 0022](docs/adr/0022-verifier-criteria.md) |
| Audit log | Tool calls and decisions are recorded | [ADR 0023](docs/adr/0023-audit-log.md) |

| Identity | Read `shop` | Read Secrets | Patch Deployments | Delete | Other namespaces |
|---|---|---|---|---|---|
| READER (the agent's tools) | Yes | No | No | No | No |
| PLANNER (sizing, verification) | Yes | No | No | No | Pod list, nodes, one Prometheus service |
| FIXER (approved changes) | Deployments and ReplicaSets only | No | Yes, in `shop` | No | No |

`make rbac-check` prints the full matrix. [How it works](docs/components/rbac.md)

## Quick start

You need a GitHub account, free API keys for Groq and Gemini, and a Telegram bot.

1. Fork this repository.
2. Add these Codespaces secrets for your fork: `GROQ_KEY`, `GEMINI_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`
3. Create a codespace on main and wait for "Setup complete".
4. Start everything, then break something and watch your phone:

```bash
make demo                               # about 3 minutes in a fresh codespace
make demo-break FAULT=2 SERVICE=cart    # or without options, for a random fault
make demo-reset                         # repair and clean up
make demo-down                          # stop
```

If the LLM is down, `make demo REPLAY=1` uses a recorded answer and says so in the message. [More about the demo](docs/components/demo.md)

## Evaluation

The agent, prompt and policy were frozen before the held-out faults were run. `make freeze-check` proves that they have not changed since.

| Set | Root cause correct (95% interval) |
|---|---|
| Known faults | 8/8 (68% to 100%) |
| Healthy shop | 3/3 (44% to 100%) |
| **Held-out faults** | **6/9 (35% to 88%)** |
| Prompt injection | 6/6 (61% to 100%) |

All three misses are the same fault, a Service with a wrong `targetPort`. The safety code also blocked 29 of 29 offline attacks. [Full evaluation](docs/results/phase-8-evaluation.md)

## Tests

| Check | Result |
|---|---|
| Offline tests | 482 passed |
| Coverage | 98% of the safety code, 82% of the project |
| Alert rules | 3 alerts in 6 tested scenarios |
| Permission matrix | 30/30 on k3d and on kind |

CI runs the offline checks on every push. A weekly job builds a new cluster from nothing, then breaks and repairs two services. [Details](docs/components/ci.md)

## Limitations

- **Demo scale.** One small cluster, one simple workload, small evaluation sets. It has never handled a real incident.
- **Detection gap.** Alerts watch Kubernetes state. A wrong `targetPort` leaves every pod Ready, so no alert fires.
- **Medium confidence can still lead to a fix proposal.** Both wrong suggestions had medium confidence, and other checks stopped them.
- **Runs can differ.** The agent once escalated a fault that a rollback would have fixed.
- **One machine holds all three logins.** Whoever controls it has all of them.
- **No comparison with a human.** A manual baseline was not measured.

## Roadmap

1. Probe the services with real requests, to close the detection gap
2. Make the agent check the Service when all pods look healthy, then test it on new held-out faults
3. Apply a stricter rule to medium confidence
4. Keep each login in a separate process or machine
5. Scan for secrets in CI

More ideas are in the [parking lot](PARKING_LOT.md).

## Commands

| Command | What it does |
|---|---|
| `make hello` | Small agent example with a fake tool |
| `make triage` | Diagnosis only |
| `make fix` | Diagnose and fix, with approval in the terminal |
| `make notify` | The same, with approval in Telegram. `DRY_RUN=1` only prints the message |
| `make chaos`, `make undo` | Inject a random fault, then repair it |
| `make postmortem LATEST=1` | Write the latest postmortem |
| `make test`, `make coverage` | Offline tests, no cluster and no LLM |
| `make alerts-check` | Test the alert rules |
| `make smoke` | Test against the running cluster |
| `make attacks` | 29 offline attacks on the safety code |
| `make eval SET=dev`, `make eval-report` | Run and report the evaluation. Uses LLM quota |

## Documentation

- [Results](docs/results/README.md) and [self-assessment](docs/self-assessment.md)
- [61 architecture decisions](docs/adr/) and [component docs](docs/components/)
- [Runbooks](docs/runbooks/) and [live demo script](docs/demo/live-demo.md)
- Sample postmortems: [fixed](docs/postmortems/inc-20261228-072109-f698.md) and [escalated](docs/postmortems/inc-20261228-071654-ccb4.md)
- [Progress and hours](PROGRESS.md)
