# Secrets and external APIs

**Where secrets live:** Codespaces secrets, delivered as environment variables. An .env file
can be committed by accident. A secret pushed to a public repo must be treated as leaked, even
if deleted later, because Git keeps history.

**If a key leaks:** revoke it, create a new one, update the secret, then restart the codespace.
Never print values. `make check-env` shows only whether each name is set.

**OpenAI-compatible endpoints:** Groq and Gemini accept the same request format, so one client
library works for both. Only the base URL, key and model name change.

**Polling vs webhook:** polling asks Telegram for updates over an outbound connection. A
webhook needs a public HTTPS URL. Polling suits a codespace that starts and stops.

**Groq free limits seen on 2026-12-22 (gpt-oss-120b, gpt-oss-20b, qwen3.8-27b):**
10 requests/min, 100 requests/day, 8K tokens/min, 200K tokens/day, per model.
At 8 calls per investigation that is about 12 investigations per model per day.
Tokens per minute is the tighter limit, so tool output must be trimmed.
