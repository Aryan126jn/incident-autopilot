# 0026 Use polling, not a webhook, for the Telegram bot

## Context
The bot must receive taps. It runs in a Codespace with no public address, and the
project may not cost money.

## Decision
Use long polling: the bot keeps asking Telegram for updates. Taps made while the
bot was off are dropped at the start.

## Alternatives considered
- Webhook: Telegram calls us, so it reacts well at scale. It needs a public HTTPS
  address and a check that calls really come from Telegram.
- Webhook through a tunnel or a public Codespaces port: opens a path from the
  internet to a program that can change the cluster.

## Consequences
- Only outgoing connections, so nothing is exposed.
- Telegram allows one poller per token. A second one is detected and reported.
- With several copies of the bot, a webhook or a queue would be needed.
