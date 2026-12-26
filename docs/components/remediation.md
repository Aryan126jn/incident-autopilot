# Remediation flow

**Files:** `core/remediate.py`, `core/approval.py`, `tools/write.py`

## What it does
`make fix` takes an incident from investigation to a verified fix. Every change needs a person's approval and passes one function, `execute()`.
diagnosis -> recommend -> show proposal -> human decides -> execute -> verify

| Command | Use |
|---|---|
| `make fix` | investigate the live shop with the LLM |
| `make fix FROM_FILE=<path>` | replay a saved diagnosis without the LLM |

## Approval
- Issued only by `approve_in_terminal()`, after a person types `yes` in a real terminal.
- Tied to the SHA-256 hash of the exact action, valid for 10 minutes from the proposal, and usable once. Any attempt uses it up, even a failed one.
- Typing done before the question appears is discarded.
- Kept in memory, so a restart cancels it.

## What `execute()` does, in order
1. Uses up the approval.
2. Loads the policy and confirms that kubectl points at the right cluster.
3. Reads the live state again and runs the policy on it.
4. Runs a server-side dry run. For resource changes, exactly one field may differ.
5. Records the old value and revision, and logs that execution started.
6. Runs kubectl with a list of arguments, never through a shell.

Every outcome is written to the audit log, including blocks.

## Key code
- `COMMANDS` maps an action type to its kubectl arguments. Without an entry there is no way to run it.
- `one_line()` removes control characters from LLM text, so it cannot draw a fake proposal in the terminal.
- `tools/write.py` is not imported by `tools/registry.py`. A test checks that the agent has no write tool.

## Failure modes
| Problem | Result |
|---|---|
| Deployment changed after the proposal | blocked; run `make fix` again |
| Nobody answers in 10 minutes | expired, no change |
| Audit log cannot be written | stops before the write |
| The write itself fails | reported as failed; check the cluster |
| Verification fails | shows the rollback command and stops |

## Limits
- The rules are enforced in Python. Someone who can edit the code or run kubectl directly can bypass them; Kubernetes RBAC would be the second layer.
- About a second passes between the last check and the write.
- A fix changes the live cluster, not the files in `k8s/`.
