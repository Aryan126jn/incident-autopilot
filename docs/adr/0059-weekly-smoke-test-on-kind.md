# 0059. Weekly smoke test on kind

## Context

Offline tests use a fake cluster. A new tool or image version can break the real setup without any change in this repository.

## Decision

Every week, GitHub Actions builds a kind cluster from nothing, applies the manifests and the RBAC rules, and runs `make smoke` with the least-privilege logins. Faults 2 and 6 are injected: one leaves a pod not ready, the other leaves all pods ready while the service is down.

It also runs when files change that only a real cluster can check, such as `k8s/`.

**kind in CI, k3d in the codespace:** kind is widely used for tests on CI runners. k3d is lighter and already works in the 8 GB codespace.

## Alternatives considered

- **k3d in both places:** simpler, but a second Kubernetes distribution showed a hidden assumption in its first run.
- **minikube:** heavier than needed here.
- **kubeconform:** checks only the shape of a manifest. Applying it to a cluster checks more.

## Consequences

- Not covered: Prometheus, metrics-server, the LLM and Telegram.
- GitHub pauses scheduled workflows after 60 days without repository activity.
