# 0027 Build the bot as a component, with approvals in memory

## Context
Approvals exist only in memory, so the code that creates one and the code that
uses it must share a process. Phase 6 adds a web server that also needs the bot.

## Decision
IncidentBot is a class without its own main program. It is started with separate
start and stop functions, so it can run next to other async code. `make notify`
is a small wrapper. Open incidents are kept in memory.

## Alternatives considered
- A separate bot process with a database: survives restarts, but adds storage,
  and a stored approval could be stolen or replayed.
- `run_polling()`: simpler, but it blocks and cannot share a process.

## Consequences
- A restart cancels all open incidents, which is the safe direction.
- One process only, so no high availability.
