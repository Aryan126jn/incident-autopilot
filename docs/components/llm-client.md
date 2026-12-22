# Component: LLM client (`core/llm.py`)

Sends a request to the first working provider and reports who answered and the tokens used.

## How it works
1. `chat()` tries each provider in config order.
2. `_try_provider()` makes up to three attempts.
3. `is_retryable()` decides whether to retry or move on.
4. `prepare_messages()` adapts the history to each provider.

## Failure modes
| Failure | Behaviour | Tested |
|---|---|---|
| Bad key | One attempt, then fallback | Yes |
| Provider unreachable | Three attempts, then fallback | Yes |
| All providers fail | Clean error | Yes |
| 429, 5xx, `Retry-After` | Wait and retry, or fall back | Not yet |
| Provider hangs | Up to about 90s before fallback | Not yet |
