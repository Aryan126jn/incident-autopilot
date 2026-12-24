# ADR 0013: Read-only kubectl tools with a pinned namespace

Status: Accepted (2026-12-24)

**Context:** The agent needs live cluster data, but its choices come from a language model and cannot be trusted. Every tool result is also resent at each step, and Groq allows 8,000 tokens per minute.

**Decision:** Provide seven narrow tools around fixed kubectl commands. The namespace is set in code, resource kinds come from an allowlist without Secret, names must match a strict pattern, and output is capped. Commands run as an argument list, never through a shell.

**Alternatives considered:**

- One general "run kubectl" tool: flexible, but the model could read Secrets or change the cluster.
- The Kubernetes Python client: avoids starting processes, but adds a dependency and is harder to compare with commands run by hand.
- An existing Kubernetes MCP server: less code to write, but broader access and less control over output size.

**Consequences:** The agent follows least privilege and cannot change anything. A fault that no tool can show stays invisible, as Checkpoint A run 6 proved. Limits are enforced in Python only, so a read-only RBAC role would add a second layer.
