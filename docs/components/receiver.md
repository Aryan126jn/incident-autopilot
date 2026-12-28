# Receiver

`receiver.py` receives Alertmanager webhooks and opens incidents in Telegram. The bot runs
in the same process. Start it with `make receiver`.

## How one alert becomes an incident

1. `POST /alerts` checks the token, the body size and the payload shape.
2. `check_labels` checks the namespace, the alert name and the service name.
3. `on_firing` looks for an open incident or a quiet period for that service.
4. `triage` waits for its turn, checks that the Deployment exists and the hourly limit,
   and then runs the agent in a worker thread.
5. `IncidentBot.open` builds the proposal from live data and sends the message.
6. `finish` frees the service and sets the quiet period.

## Key code

- `is_trusted` uses `hmac.compare_digest`, which takes the same time for any wrong token.
- `SYMPTOMS` holds the only alert text the agent can see, worst symptom first.
- `active` has one entry per service. It is changed without an `await` in between, so two
  requests cannot both open an incident.
- `one_at_a_time` is a lock around triage, so a burst of alerts queues.
- `load_replay` reads the replay file once at the start. No request can change it.

## Answers

| Code | Meaning |
|---|---|
| 200 | Accepted. Alerts that fail a check are ignored and audited |
| 401 | Wrong or missing token |
| 413 | Body larger than `max_body_bytes` |
| 422 | Not a valid Alertmanager payload |

`GET /healthz` returns 503 when another program polls with the same bot token.

## Quiet period after an incident

| Ending | Quiet for |
|---|---|
| Rejected, expired, escalated, failed | `recheck_interval_seconds` (5 min) |
| Fixed and verified | 60s |
| Resolved by itself | None |

## Audit events

`alert_received` (starts_at, fingerprint, alertname, service), `alert_resolved` (ends_at)
and `alert_ignored` (reason) use the id of the incident they belong to. Alerts that belong
to no incident use the id `receiver`.

## Testing without the LLM

`make receiver REPLAY=<saved diagnosis>` skips the LLM. `make webhook-test` sends one
made-up alert. Do not apply a replayed fix on a healthy shop: it is a real change.

## Failure modes

- Receiver down: nobody is notified until it runs again and the alert repeats.
- Crash: open incidents are lost, and their old buttons only answer "closed or unknown".
- Triage fails: the phone gets a short message asking for a manual check.
- More than 6 triage runs in an hour: further alerts are only written to the audit log.
- An escalated incident is closed at once, so the phone is not told when its alert ends.
