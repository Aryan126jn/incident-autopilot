# ShopServiceUnavailable

**What it means for users:** every request to this service fails.

First checks (read-only):

1. `kubectl -n shop get deploy,pods,svc`
2. `kubectl -n shop get endpointslices`
3. `kubectl -n shop describe svc <service>`
4. `kubectl -n shop get events --sort-by=.lastTimestamp`
