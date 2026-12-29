# Incident Autopilot

[![CI](https://github.com/Aryan126jn/incident-autopilot/actions/workflows/ci.yml/badge.svg)](https://github.com/Aryan126jn/incident-autopilot/actions/workflows/ci.yml)
[![Smoke](https://github.com/Aryan126jn/incident-autopilot/actions/workflows/smoke.yml/badge.svg)](https://github.com/Aryan126jn/incident-autopilot/actions/workflows/smoke.yml)

An AI agent that investigates Kubernetes incidents with read-only tools, recommends a fix
with evidence, and applies it only after human approval and a code-enforced policy check.

**Status:** works end to end on a demo cluster, from the alert to a verified fix and a postmortem.

## Quick start
1. Add these Codespaces secrets: GROQ_KEY, GEMINI_KEY, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
2. Create a codespace on main and wait for "Setup complete"
3. Run `make check-env`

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
