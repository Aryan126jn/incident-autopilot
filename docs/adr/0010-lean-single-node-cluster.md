# ADR 0010: Lean single-node cluster

Status: Accepted (2026-12-23)

**Context:** The cluster shares 8 GB of RAM with Docker, the VS Code server and, later, Prometheus.

**Decision:** Run one k3s server with no agents. Disable the ingress controller, service load balancer and local storage, and create no k3d load balancer. Keep metrics-server.

**Alternatives considered:**

- Multi-node cluster: allows node-failure tests, but uses more memory.
- k3s defaults: run add-ons that nothing here uses.
- Managed cloud cluster: costs money.

**Consequences:** The empty cluster used about 620 MB. Node failures cannot be tested, services are reached by port-forward, and persistent volumes are unavailable.
