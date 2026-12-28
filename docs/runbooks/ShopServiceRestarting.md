# ShopServiceRestarting

**What it means for users:** requests are dropped each time a pod restarts.

First checks (read-only):

1. `kubectl -n shop get pods`
2. `kubectl -n shop describe pod <restarting pod>`
3. `kubectl -n shop logs <restarting pod> --previous`
4. `kubectl top pods -n shop`
