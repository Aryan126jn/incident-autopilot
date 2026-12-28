# 0049. Freeze the agent before held-out faults exist

## Context

A held-out set is only fair if the system cannot be adapted to it.

## Decision

`eval/freeze.json` stores the SHA-256 hash of every file that shapes the agent's answers, plus `policy.yaml`. The commit is tagged `eval-freeze`. `make freeze-check` compares the files with the record, and `eval.py` refuses to run when they differ. The flag `--contaminated` allows a run, but marks its results. A freeze can be written only once.

## Alternatives considered

- **A promise not to change anything:** free, but nobody can check it.
- **The Git tag only:** shows the state, but does not stop a run on changed files.

## Consequences

- Weaknesses found during the evaluation become findings, not quick fixes.
- The hashes do not cover the model behind the API. A provider can change it without notice.
- The author knew the three held-out fault classes in advance, because they were planned early. The prompt was never tested on them.
