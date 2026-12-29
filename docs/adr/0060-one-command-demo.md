# 0060. One-command demo with hygiene and a replay mode

## Context

A demo must work on any day, also when the LLM provider is down. Old exit codes on restarted pods misled the agent in Phase 8.

## Decision

`make demo` starts everything, can be repeated, times each part and stops at the first problem.

- **Hygiene:** undo an active fault, replace pods that have restarted, delete events, and wait until no alert is firing.
- **Replay mode:** `make demo REPLAY=1` uses a recorded answer of the agent. Everything after the diagnosis is real: recommendation, approval, policy, change, verification and postmortem. The message starts with "REPLAY, no LLM used".

## Alternatives considered

- **A recorded video only:** safe, but proves less.
- **Replay without a label:** dishonest.
- **Pull images while the codespace is created:** not needed. A fresh start takes 189s, and the limit is 300s.

## Consequences

- Replay mode works for one fault only: a bad image in `payments`.
- Memory sizing uses the observed peak only after 10 minutes. Before that it uses current use and says so.
