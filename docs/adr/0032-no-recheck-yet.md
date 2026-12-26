# 0032 Leave the re-check of ignored incidents to Alertmanager

## Context
A rejected or ignored incident may still be broken. The notification standard
says when it is checked again.

## Decision
Do not build a re-check in this phase. The message says honestly that there is no
automatic re-check yet. In Phase 6, Alertmanager repeats alerts that are still
active.

## Alternatives considered
- A timer in the bot that checks once more: about 20 minutes of work that Phase 6
  would replace.

## Consequences
- Until Phase 6, the person must check again.
- The message text must be changed when Alertmanager is connected.
