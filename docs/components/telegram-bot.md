# Telegram bot

## What it does

Sends the standard incident message to one private Telegram chat, takes the
decision (apply, custom value, details, reject), runs the approved fix, checks
the recovery and reports back.

| File | Job |
|---|---|
| bot/message.py | Builds the texts. No network. |
| bot/telegram_bot.py | IncidentBot: open incidents, taps, typed values, running the fix |
| bot/notify.py | One-shot command `make notify` |
| core/identity.py | Decides whether a Telegram user may act |
| core/duration.py | How long the problem has been happening |

## How it works

1. `open()` builds the proposal from live cluster data and sends the message.
2. An incident without a safe fix is sent without buttons and closed at once.
3. Otherwise it waits in memory until a tap, or until the approval time is over.
4. Apply or Confirm creates an approval, then `execute()` and `verify()` run.
5. The message is edited to the final state, and a new message gives the result.

States: open -> working -> closed, or open -> closed (rejected, expired, stopped).

## Key code

- `safe()` makes LLM and cluster text harmless: one line, shortened, HTML
  escaped, and link-like words placed in code tags so they cannot be tapped.
- `buttons()` returns nothing without an action, so an escalation cannot have a
  fix button.
- `find_problem()` holds all reasons to refuse a tap: unknown incident, already
  decided, expired, unknown button, outdated message.
- `start_fix()` changes the state before the first `await`. Two quick taps
  therefore start one fix.
- `approve_in_telegram()` in core/approval.py checks the identity again by
  itself, then uses the same `_issue()` function as the terminal.
- `asyncio.to_thread()` runs kubectl work and the health check in a worker
  thread, so the bot keeps answering.

## Failure modes

| Problem | What happens |
|---|---|
| Wrong chat or user | Ignored, logged once per sender |
| Double tap | Second tap refused, one change only |
| Bot restarted | Open incidents are gone. Old buttons are refused and removed. |
| Telegram down before sending | Incident closed as "not delivered" |
| Telegram down during a fix | The fix and the check still finish and are logged |
| Second program polls with the same token | Clear error, open incident cancelled |
| Deployment changed after the message | Blocked by the policy check |
| Fix does not help | "Not recovered" with the command to go back. Nothing else is tried. |

## Limits

- Whoever holds the unlocked phone can approve.
- Messages are stored on Telegram's servers. Environment values in a rollback
  diff are hidden, but evidence text written by the LLM is not checked for
  private values.
- Without an alert, "how long" is an estimate from the age of the failing pod.
- One custom value can be typed at a time.
- An ignored or rejected incident opens again only while the receiver runs and the alert still fires.
