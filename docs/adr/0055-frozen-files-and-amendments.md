# 0055. Frozen files stay unchanged, with a protocol for exceptions

## Context

The evaluation describes nine files at commit 892274a. RBAC needed another login for `tools/kube.py`, which is one of them.

## Decision

Do not edit the file. It passes its environment to kubectl, so the standard `KUBECONFIG` variable selects the login from outside.

If a frozen file must change one day, all of this is required: only infrastructure or a labelled safety change, a test that shows equal behaviour, a new entry in `eval/freeze.json` that keeps the original record, and a note in the results about which commit each number belongs to.

## Alternatives considered

- **Edit the file and record an amendment:** allowed, but not needed.

## Consequences

- `make freeze-check` still proves that the shipped agent is the evaluated agent, and CI runs it on every push.
- `make rbac-same` compares the 7 read-only tools under both logins: 39 calls, 0 different, also with a fault present.
