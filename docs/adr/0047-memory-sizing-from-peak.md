# 0047. Size memory from the observed peak

## Context

ADR 0020 sized memory from one current reading, so the recommendation changed between runs (96Mi and 112Mi).

## Decision

Use the highest working-set memory of the healthy replicas in the last 30 minutes, read from Prometheus. The margins and policy limits stay the same. If Prometheus is unreachable, gives an unusable answer or has less than 10 minutes of data for a pod, use current use from metrics-server. The formula text always says which source was used.

This follows the idea of the Kubernetes Vertical Pod Autoscaler: observed peak plus a margin. Prometheus is read with `kubectl get --raw` through the Kubernetes API, so there is no port-forward and no new process.

## Alternatives considered

- **Install the Vertical Pod Autoscaler:** a standard tool, but more components and it needs longer history.
- **A longer window:** catches rare peaks, but the demo cluster rarely runs for hours.
- **Port-forward to Prometheus:** one more process that can fail.

## Consequences

- Repeated runs give the same value while the peak stays in the window.
- A peak older than 30 minutes is not seen. The margin has to cover it.
- Right after a cluster start, sizing falls back to current use.
