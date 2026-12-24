# Triage agent

Files: `core/triage.py` (entry point), `core/prompts.py` (system prompt),
`core/diagnosis.py` (contract and validation), `core/agent.py` (loop).

## What it does

`make triage` investigates the `shop` namespace and prints one validated diagnosis.
Optional: `SERVICE`, `SYMPTOM` and `PROVIDER`, for example
`make triage SERVICE=cart PROVIDER=gemini`.

## How it works

1. `build_task()` turns the alert details into one short task.
2. `run_agent()` lets the model call read-only tools, one step at a time.
3. The model ends the run by calling `submit_diagnosis`.
4. `parse_diagnosis()` checks the answer. One repair attempt is allowed.
5. Any failure becomes `safe_escalation()`: a human must investigate.
6. The result is printed and appended to `.state/triage-log.jsonl`.

## What is validated

- The JSON is readable, with no missing or unknown fields.
- Categories, confidence and action come from fixed lists.
- There are 3 to 5 evidence items, each citing a tool that returned a result earlier.
- The fields agree with each other. Low confidence must mean escalate.

The model proposes only an action type. It has no field for numeric values.

## Rules enforced by the loop

- A repeated call is refused, and the model is told which step already ran it.
- In the last two steps only `submit_diagnosis` is accepted.

Both rules began as prompt instructions, which the model sometimes ignored.

## Failure modes

| Problem | Result |
|---|---|
| All providers fail | Escalate, status "stopped: LLM unavailable" |
| Two invalid answers | Escalate, status "stopped: invalid output" |
| No answer in time | Escalate, status "stopped: step limit" |
| Primary provider is rate limited | The fallback continues the same investigation |

## Known limits

- A valid diagnosis can still be wrong. Validation checks form and consistency.
- The prompt asks the model to ignore instructions found in tool output. The real
  protection is that its tools cannot change anything.

Results: `docs/results/checkpoint-a.md`.