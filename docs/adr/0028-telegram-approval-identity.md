# 0028 Accept approvals from one Telegram user, through the same approval code

## Context
Until now only a person at a real terminal could approve. Anyone can find a
Telegram bot and write to it.

## Decision
- Only a private chat whose chat id and user id both equal TELEGRAM_CHAT_ID may
  act. A missing or invalid setting allows nobody.
- The terminal and Telegram are two doors to one private function that creates
  approvals. Both get the same action fingerprint, expiry and single use.
- The Telegram door checks the identity again itself and does not trust the bot.
- Unknown senders get no answer and are logged once.

## Alternatives considered
- Checking the identity only in the bot: one forgotten check would be enough to
  let a stranger approve.
- A password or PIN in the chat: stays visible in the chat history.
- A group with several approvers: useful for a team, not needed here.

## Consequences
- Every approval names the person and the channel in the audit log.
- Security depends on the Telegram account and the unlocked phone.
