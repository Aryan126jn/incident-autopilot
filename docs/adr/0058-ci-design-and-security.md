# 0058. CI design and workflow security

## Context

Checks ran only when someone remembered them. Workflows run code from the internet, so they are also a target.

## Decision

On every push and pull request: lint, tests with the coverage gate, alert rules and the freeze check. For every workflow:

- `permissions: contents: read`
- no secrets and no LLM calls
- `pull_request`, never `pull_request_target`
- actions pinned to a full commit, updated by Dependabot
- `persist-credentials: false`, a time limit and a concurrency group

## Alternatives considered

- **Pin actions to a tag:** a tag can be moved to other code.
- **A self-hosted runner:** risky on a public repository, because strangers can propose code.
- **LLM calls in CI:** need a secret, use the daily limit and can fail at random.

## Consequences

- A pull request from a stranger can be tested without giving it any access.
- CI does not judge the quality of the agent. That is what `make eval` is for.
