# Incident Autopilot

[![CI](https://github.com/Aryan126jn/incident-autopilot/actions/workflows/ci.yml/badge.svg)](https://github.com/Aryan126jn/incident-autopilot/actions/workflows/ci.yml)
[![Smoke](https://github.com/Aryan126jn/incident-autopilot/actions/workflows/smoke.yml/badge.svg)](https://github.com/Aryan126jn/incident-autopilot/actions/workflows/smoke.yml)

An AI agent that investigates Kubernetes incidents with read-only tools, recommends a fix
with evidence, and applies it only after human approval and a code-enforced policy check.

**Status:** works end to end on a demo cluster, from the alert to a verified fix and a postmortem. Kubernetes itself limits what each part may do.

## Quick start
1. Add these Codespaces secrets: GROQ_KEY, GEMINI_KEY, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
2. Create a codespace on main and wait for "Setup complete"
3. Start everything, then break something and watch your phone:

```bash
make demo                          # about 3 minutes in a fresh codespace
make demo-break FAULT=2 SERVICE=cart
make demo-reset                    # repair and clean up
make demo-down                     # stop
```

If the LLM is down, `make demo REPLAY=1` uses a recorded answer and says so in the message. [More about the demo](docs/components/demo.md).

## Docs
- [Decisions](docs/adr/) | [Components](docs/components/) | [Results](docs/results/)
- [Progress](PROGRESS.md) | [Parking lot](PARKING_LOT.md)

## Try it

| Command | What it does |
|---|---|
| `make cluster-up shop-up` | Start the cluster and the demo shop |
| `make notify` | Diagnose, send the incident to Telegram, fix after approval |
| `make notify DRY_RUN=1` | Print the message without sending it |
| `make fix` | The same flow with approval in the terminal |
| `make test` | All tests, with no cluster, network or LLM |

Add `FROM_FILE=<path>` to `make notify` or `make fix` to replay a saved diagnosis
without using the LLM.

### Automatic alerts (about 10 minutes)

```bash
make cluster-up shop-up   # the demo cluster and its three services
make monitoring-up        # Prometheus, Alertmanager and the alert rules
make receiver             # web server and Telegram bot, leave it running
```

In a second terminal, send one made-up alert. It starts one real triage:

```bash
make webhook-test
```

Then break something for real. The incident reaches Telegram about two minutes later,
without any other command:

```bash
make chaos                # one random fault
make undo                 # restore the service afterwards
```

## Permissions

The LLM never holds a login that can change anything. Kubernetes enforces this, even if the Python checks fail.

| Identity | Read `shop` | Read Secrets | Patch Deployments | Delete | Other namespaces |
|---|---|---|---|---|---|
| READER (triage, LLM side) | Yes | No | No | No | No |
| PLANNER (sizing, verification) | Yes | No | No | No | Pod list, nodes, one Prometheus service |
| FIXER (approved changes) | Deployments and ReplicaSets only | No | Yes, in `shop` | No | No |

`make rbac-check` prints the full matrix. [How it works](docs/components/rbac.md).

## Tests and checks

```bash
make test            # offline tests, no cluster and no LLM
make coverage        # with a gate: 95% for safety code, 80% overall
make alerts-check    # alert rules against made-up metrics
make smoke           # needs a running cluster, breaks and repairs two services
```

CI runs the offline checks on every push. A weekly job builds a new cluster from nothing. [Details](docs/components/ci.md), [Phase 9 results](docs/results/phase-9-hardening.md).

## Evaluation

The agent is measured on faults with pre-registered answers. Known faults, held-out faults, a healthy shop and prompt injection are reported separately.

```bash
make attacks              # 29 offline attacks on the safety code, no LLM
make eval SET=dev         # needs the cluster and uses LLM quota, resumable
make eval-report
make freeze-check         # proves the agent did not change after the freeze
```

| Set | Root cause correct (95% interval) |
|---|---|
| Known faults | 8/8 (68% to 100%) |
| Healthy shop | 3/3 (44% to 100%) |
| **Held-out faults** | **6/9 (35% to 88%)** |
| Prompt injection | 6/6 (61% to 100%) |

On one held-out fault the agent twice suggested a wrong fix. The safety code offered neither. [Full results](docs/results/phase-8-evaluation.md), [how it works](docs/components/eval.md).

## Postmortems

When an incident closes, a blameless postmortem is written from the audit log by plain code, without an LLM. To write one yourself:

```bash
make postmortem LATEST=1
make postmortem INCIDENT=<incident id>
make postmortem ALL=1
```

The files are in `.state/postmortems/`. Samples: [fixed](docs/postmortems/inc-20261228-072109-f698.md) and [escalated](docs/postmortems/inc-20261228-071654-ccb4.md). How it works: [docs/components/scribe.md](docs/components/scribe.md).
