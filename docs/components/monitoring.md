# Monitoring

Prometheus, Alertmanager and kube-state-metrics in the namespace `monitoring`.
Install with `make monitoring-up`, remove with `make monitoring-down`.

## What each part does

| Part | Job |
|---|---|
| kube-state-metrics | Turns Kubernetes object state into metrics: replicas, endpoints, restarts |
| cAdvisor (in the kubelet) | Memory and CPU use of containers |
| Prometheus | Collects both every 15s and checks the alert rules every 15s |
| Alertmanager | Groups alerts and sends them to the receiver |

metrics-server is separate: it serves `kubectl top` and keeps no history.

## Files

- `monitoring/values.yaml`: chart settings, scrape jobs, memory limits
- `monitoring/rules/shop-alerts.yml`: the alert rules
- `monitoring/alertmanager.yml`: routing and grouping
- `monitoring/render.py`: adds the repeat time from policy.yaml and the webhook address
  from config.yaml, then writes the final files to `.state/monitoring/`

## Rules

| Alert | Fires when | For |
|---|---|---|
| ShopServiceUnavailable | A Service has no ready endpoint | 1 min |
| ShopServiceDegraded | Fewer replicas are available than wanted | 1 min |
| ShopServiceRestarting | A pod restarted more than twice in 10 min | 30s |

- ShopServiceUnavailable takes all Services and removes those with a ready endpoint. An
  EndpointSlice carries its Service name only as a label, so that label is allowed in
  `metricLabelsAllowlist`.
- ShopServiceRestarting ignores deleted pods, so it ends soon after a fix.
- Restarting the Codespace restarts every pod once. The limit of two avoids an alert then.

## Timing

Fault, up to 15s to scrape, 1 min `for`, 10s `group_wait`, webhook. Measured: the webhook
arrived 85s after the fault, and the resolved message 41s after the repair.

`startsAt` in the webhook is the time the alert fired, not the time the fault began. It was
75s late in the test, so detection time must be measured from the chaos log.

## Checks

`make alerts-check` runs `promtool check rules`, `amtool check-config` and a routing test.
`make monitoring-up` runs it first, so a broken rule is never installed.

## Failure modes

- Prometheus or kube-state-metrics is down: no alert fires, and nothing reports it.
- A pod is ready but answers wrongly: no alert, because no real requests are sent.
- The Docker gateway address changes: `make monitoring-up` stops and says so.
- The Prometheus pod is replaced: its history is lost.
