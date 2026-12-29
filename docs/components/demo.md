# Demo

**Files:** `scripts/demo.sh`, `demo/replay-payments-bad-image.json`

## Commands

| Command | What it does |
|---|---|
| `make demo` | Starts everything and prints the time of each part |
| `make demo-break` | Injects a random fault. Or choose: `FAULT=1 SERVICE=cart` |
| `make demo-reset` | Repairs the shop, cleans up, starts a new receiver |
| `make demo-down` | Stops the receiver and the cluster |
| `make demo REPLAY=1` | Backup for when the LLM is down |

## How it works

1. Check secrets, Docker and free memory.
2. Start the cluster, shop, monitoring and identities, and check the permissions.
3. Undo an active fault, replace restarted pods and delete events.
4. Start the receiver in the background. Its log is `.state/receiver.log`.
5. Wait until Prometheus sees all three services and no alert is firing.

## Key code

- `step()` runs one part quietly, and shows its log only if it fails.
- `setsid` gives the receiver its own session, so it keeps running when the terminal closes.
- `receiver_runs()` also checks the process name, because numbers are reused after a restart.
- `load_replay()` in `receiver.py` validates the recorded answer like a fresh one and labels it.

## Good to know

- A random fault can end without a fix. That is correct for a missing Secret, for example. To show an approval, use `FAULT=1` (memory) or `FAULT=2` (image).
- Wait 10 minutes after the start if you want to show memory sizing from the observed peak.
- After an incident without a fix, run `make demo-reset`. Otherwise the alert opens a new incident after 5 to 10 minutes, and that uses LLM quota.

## Failure modes

| Problem | What to do |
|---|---|
| A secret is `MISSING` | Allow this repository to use it in the Codespaces settings, then restart the codespace |
| The bot does not answer | Another receiver uses the same bot, maybe in a second codespace. Stop it |
| The LLM is down or the quota is used up | `make demo REPLAY=1` |
| "The last fault was not cleaned up yet" | `make demo-reset` |
