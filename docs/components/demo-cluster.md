# Demo cluster and shop

## What it does
Provides a small, disposable Kubernetes environment for Incident Autopilot to investigate.

## How it works
- k3d runs a single k3s node as a Docker container inside the Codespace.
- Namespace `shop` runs three services: `payments`, `cart` and `auth`.
- Each service has its own ConfigMap, Secret, Deployment (2 replicas) and Service.
- All three run podinfo 6.17.0 and hold about 50 MB in memory, like a service with a cache.

## Commands
| Command | Effect |
|---|---|
| `make cluster-up` | Create the cluster, or start it if it exists |
| `make cluster-down` | Delete the cluster |
| `make shop-up` | Apply the manifests and wait for every rollout |
| `make shop-down` | Delete the `shop` namespace |
| `make snapshot` | Save healthy images, resources and node capacity to `.state/` |

## Key settings
- `maxUnavailable: 1, maxSurge: 0`: replaces one pod at a time without an extra pod. A bad rollout shows as 1 of 2 ready. The cost is half capacity during a rollout.
- Requests 50m CPU and 64Mi, limits 200m CPU and 128Mi. Measured memory use is about 61Mi per pod.
- ConfigMap and Secret keys are required, so a missing one stops a new container from starting.
- `scripts/snapshot.py` refuses to save unless every deployment is fully ready.

## Failure modes
- Codespace restart: run `make cluster-up`, then `make shop-up`. If the cluster does not recover, delete and recreate it. All of its configuration is in Git.
- `kubectl top` reports no metrics for a minute or so after pods start.
- Pulling images needs access to Docker Hub.
