# Incident Autopilot

An AI agent that investigates Kubernetes incidents with read-only tools, recommends a fix
with evidence, and applies it only after human approval and a code-enforced policy check.

**Status:** Phase 0 (setup) complete. The agent is not built yet.

## Quick start
1. Add these Codespaces secrets: GROQ_KEY, GEMINI_KEY, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
2. Create a codespace on main and wait for "Setup complete"
3. Run `make check-env`

## Docs
- [Decisions](docs/adr/) | [Components](docs/components/) | [Learning notes](docs/learn/)
- [Progress](PROGRESS.md) | [Parking lot](PARKING_LOT.md)
