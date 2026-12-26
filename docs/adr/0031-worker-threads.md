# 0031 Run kubectl work and the health check in worker threads

## Context
The bot is async: one thread handles all taps. The health check can take 180
seconds and would freeze the bot.

## Decision
Each fix runs as a background task, and its blocking calls run in a worker thread
with `asyncio.to_thread`. The incident is marked as working before anything
waits. Progress edits one message, and the result is a new message.

## Alternatives considered
- Rewrite execute() and verify() as async code: changes tested safety code and
  the terminal path for no benefit.
- A task queue such as Celery: needs extra services, too much for one user.

## Consequences
- The bot answers during a fix, and a second tap is refused.
- If Telegram fails during a fix, the fix and the check still finish.
