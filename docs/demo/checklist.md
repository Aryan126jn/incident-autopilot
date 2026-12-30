# Pre-interview checklist

## The day before
- [ ] CI and Smoke badges are green
- [ ] The Smoke workflow is still enabled. GitHub pauses it after 60 days without activity
- [ ] The codespace still exists and starts
- [ ] Codespaces hours are left for this month
- [ ] One full run of the [demo script](live-demo.md)

## 20 minutes before
- [ ] Start the codespace. A new one needs about 3 minutes
- [ ] No other codespace runs a receiver, because they cannot share the bot
- [ ] `make demo` ends with READY. It also creates new 8-hour logins
- [ ] LLM quota is available
- [ ] Keep the codespace awake in a second terminal: `while true; do date; sleep 60; done`. It stops after 30 idle minutes by default
- [ ] Phone charged, Telegram open, other notifications muted

## 10 minutes before
- [ ] The pods have 10 minutes of history, for memory sizing
- [ ] Tabs open: README, evaluation results, Actions page, terminal
- [ ] Terminal font is large enough to read on a shared screen
- [ ] No keys, chat IDs or private chats are visible

## Afterwards
- [ ] `make demo-down`
- [ ] Stop the codespace
- [ ] Write down every question you could not answer
