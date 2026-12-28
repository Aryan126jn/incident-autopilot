# 0033. Lean Prometheus chart

## Context

The Codespace has 8 GB for the cluster, the editor and the bot. We need metrics, alert rules and alert routing, but no dashboards.

## Decision

Use the `prometheus-community/prometheus` chart, pinned to 31.3.3, with Prometheus, Alertmanager and kube-state-metrics only. Three scrape jobs every 15 seconds, 6 hours of data and no persistent volume.

## Alternatives considered

- kube-prometheus-stack: the common production choice, but it adds the Operator, its custom resources and Grafana, which we do not need.
- Grafana alerting: needs Grafana and still needs a metrics source.
- A small polling script: kept as the fallback plan, it was not needed.

## Consequences

The three monitoring pods used about 78Mi after the install. Metrics are lost when the Prometheus pod is replaced, which is fine for a demo and wrong for production.
