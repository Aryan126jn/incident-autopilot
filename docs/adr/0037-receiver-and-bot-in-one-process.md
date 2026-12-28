# 0037. Receiver and bot run in one process

## Context

Approvals live in the memory of the bot. Telegram allows one poller per token.

## Decision

FastAPI starts and stops the bot in its lifespan. Uvicorn gets the app object, so it can only run one worker. Slow work runs in worker threads.

## Alternatives considered

- Two processes with a queue: more reliable, but needs a broker and shared state.
- Several workers: each would start its own poller and have its own approvals.

## Consequences

Simple to run and to explain. A crash loses the open incidents. The alert repeats, so a new incident should follow, but this was not tested live.
