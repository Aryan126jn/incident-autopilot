# 0038. Authenticate and validate every webhook

## Context

Anything inside the cluster can reach the receiver. Text from an alert would end up in front of an LLM.

## Decision

Require a shared bearer token, limit the body size and accept only the expected payload shape. Check namespace, alert name and service against allowlists. The agent gets a fixed phrase chosen by alert name, never text from the webhook.

## Alternatives considered

- Trust the internal network: one compromised pod could start incidents.
- Mutual TLS: stronger, but it needs certificate handling.
- Clean the alert text: easy to get wrong, a fixed phrase cannot carry an attack.

## Consequences

Follows OWASP LLM01 (prompt injection) and fail-closed design. Traffic is plain HTTP on the local Docker network. The token is in a Kubernetes Secret and a gitignored file.
