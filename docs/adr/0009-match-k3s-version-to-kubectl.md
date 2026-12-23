# ADR 0009: Pin the k3s image to the kubectl version

Status: Accepted (2026-12-23)

**Context:** k3d 5.9.0 creates a Kubernetes 1.35.5 cluster by default, while kubectl is 1.37.4. The Kubernetes version skew policy supports a difference of one minor version.

**Decision:** Create the cluster with the explicit image `rancher/k3s:v1.37.4-k3s1`.

**Alternatives considered:**

- Use the k3d default: outside the supported skew.
- Downgrade kubectl: also valid, but moves to an older release for no benefit.

**Consequences:** Client and server match exactly and the cluster is reproducible. Both versions must be upgraded together.
