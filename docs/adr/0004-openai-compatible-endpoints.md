# ADR 0004: OpenAI-compatible endpoints for both LLM providers
Status: Accepted | Date: 2026-12-22

## Context
Free tiers have tight limits, so the agent needs a primary and a fallback provider.

## Decision
Call Groq (primary) and Gemini (fallback) through the openai library. Keep base URLs and model
names in config.

## Alternatives considered
- Native SDK per provider: more features, but two code paths to maintain.
- LangChain or a gateway: more abstraction to learn and explain.

## Consequences
Good: switching provider is a config change.
Bad: some provider-specific features are unavailable, and compatibility is not perfect.
