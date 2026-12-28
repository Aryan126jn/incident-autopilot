# 0035. Alert grouping and one source for the repeat time

## Context

One fault can raise several alerts. An incident that was ignored must come back, but not right after the person pressed Reject.

## Decision

Group by namespace and service, wait 10 seconds for related alerts, and send changes every 30 seconds. The repeat time is `approval.recheck_interval_seconds` in policy.yaml. `monitoring/render.py` passes it to Alertmanager, and the Telegram texts read the same value.

## Alternatives considered

- A repeat time written in alertmanager.yml: a second copy that can drift.
- Hours between repeats, common in production: too slow for a demo.

## Consequences

After Reject or expiry the service is quiet for 5 minutes. The next repeat then comes 5 to 10 minutes after the decision, which is what the message says.
