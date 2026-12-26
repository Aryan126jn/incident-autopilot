# 0029 Send HTML messages with all outside text escaped

## Context
The message contains text written by an LLM, which can be influenced by logs.
Telegram allows 4096 characters per message.

## Decision
- Use Telegram's HTML mode. Outside text is put on one line, shortened and
  escaped. Link-like words go into code tags. Link previews are off.
- The main message holds what is needed to decide. The exact action, command,
  full evidence and rollback changes are in Details.
- Values of environment variables in rollback changes are hidden.
- Order: severity and impact first, as in common incident practice.

## Alternatives considered
- MarkdownV2: many more characters need escaping, so mistakes are easier.
- Plain text: safest, but hard to read on a phone.

## Consequences
- LLM text cannot add formatting, links or fake lines (OWASP: insecure output
  handling). It can still contain wrong statements, so a person must read it.
