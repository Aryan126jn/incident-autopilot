# Read-only tools

Files: `tools/kube.py` (the tools), `tools/registry.py` (schemas and dispatch).

## What it does

Gives the triage agent seven ways to look at the `shop` namespace, and no way to
change it.

| Tool | Returns |
|---|---|
| list_pods | Ready replicas, ready endpoints per service, pod states and last exits |
| get_events | Warnings from the last 30 minutes, with repeats grouped |
| get_logs | First and last log lines, optionally from the previous container |
| describe_resource | Current state and conditions, without events |
| get_metrics | CPU and memory use per pod, with requests and limits |
| get_resource_yaml | Configured spec or data, without default noise |
| get_rollout_history | Recent revisions and the fields that changed in each |

## Safety

- The namespace is fixed in code. No tool accepts one.
- Resource kinds come from an allowlist. Secret is not on it.
- Names must match a strict pattern, so flags and shell characters are refused.
- Commands run as an argument list, never through a shell.
- No tool reads local files, so `.state/` is out of reach.

## Key code

- `kubectl()` is the only place that starts a process. It adds the namespace and
  both timeouts.
- `cap_text()` cuts the middle of long text, because the start and end matter most.
- `age()` converts timestamps to "5m ago", so the model does no time arithmetic.
- `run_tool()` runs only tools from the toolset it was given, adds the tool name to
  each result, and applies a final size cap.

## Failure modes

| Problem | What the model sees |
|---|---|
| Invalid name or forbidden kind | A short error saying what is allowed |
| Resource not found | The kubectl error, cut to 300 characters |
| kubectl hangs or is missing | "kubectl did not run" with the error type |
| Unexpected tool bug | "tool failed" with the error type, never a traceback |
| Pod too new for metrics | "no data" for that pod |

## Known limits

- ConfigMap values and literal environment values are visible to the model.
- get_metrics reads the resources of the first container only.
- kubectl uses the developer's own cluster credentials. Read-only access is enforced
  by this code, not yet by Kubernetes RBAC.