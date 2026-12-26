# 0030 Confirm a typed custom value before it is applied

## Context
A typed value is easy to get wrong, and an approval must cover exactly what the
person agreed to.

## Decision
The value is checked against the live safe range. If it is fine, the bot repeats
the exact action and its side effects with Confirm and Cancel. Confirm works only
on the newest confirm message. Buttons carry an incident id and an action code,
never a value.

## Alternatives considered
- Apply the typed value at once: one step less, but a typing mistake goes live.
- Put the value into the button data: a value would then come from outside.

## Consequences
- One extra tap for a custom value.
- Confirming one value can never start another one. This is covered by tests.
