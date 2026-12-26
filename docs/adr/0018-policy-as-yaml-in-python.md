# 0018: Policy as YAML, enforced in Python, deny by default

## Context
An AI agent proposes changes to a cluster, so the limits must be explicit, reviewable and testable.

## Decision
Keep the rules in `policy.yaml` and enforce them with a pure Python function that denies by default. A missing or invalid file stops all changes. This follows policy as code and least privilege.

## Alternatives considered
- **OPA/Gatekeeper or Kyverno:** the usual choice in production, but extra components and memory on an 8 GB codespace.
- **ValidatingAdmissionPolicy:** built into Kubernetes, but it cannot see the diagnosis, its confidence or the human approval.
- **Rules inside the code:** harder to review and to change.

## Consequences
- Easy to test without a cluster, and changes are visible in Git.
- Protects against the LLM, bugs and mistakes, not against someone who edits the code or uses kubectl directly.
