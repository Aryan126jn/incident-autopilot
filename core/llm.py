"""LLM client: tries providers in config order, with retries and backoff."""
import logging
import os
import random
import time
from dataclasses import dataclass

from openai import APIConnectionError, APIStatusError, OpenAI
from openai.types.chat import ChatCompletionMessage

log = logging.getLogger(__name__)


class LLMUnavailableError(RuntimeError):
    """Every configured provider failed."""


@dataclass
class LLMReply:
    message: ChatCompletionMessage
    provider: str
    model: str
    total_tokens: int


def is_retryable(exc: Exception) -> bool:
    if isinstance(exc, APIConnectionError):  # also covers timeouts
        return True
    return isinstance(exc, APIStatusError) and (
        exc.status_code == 429 or exc.status_code >= 500
    )


def retry_after_seconds(exc: Exception) -> float | None:
    if not isinstance(exc, APIStatusError):
        return None
    try:
        return float(exc.response.headers["retry-after"])
    except (KeyError, ValueError):
        return None

# Google's documented placeholder for tool calls that Gemini did not generate.
PLACEHOLDER_SIGNATURE = {
    "google": {"thought_signature": "skip_thought_signature_validator"}
}


def prepare_messages(messages: list, thought_signatures: bool) -> list:
    """Adapt tool calls in the history to what this provider accepts."""
    prepared = []
    for message in messages:
        if message.get("tool_calls"):
            calls = [dict(call) for call in message["tool_calls"]]
            for call in calls:
                if thought_signatures:
                    call.setdefault("extra_content", PLACEHOLDER_SIGNATURE)
                else:
                    call.pop("extra_content", None)
            message = {**message, "tool_calls": calls}
        prepared.append(message)
    return prepared

class LLMClient:
    def __init__(self, config: dict):
        self.config = config["llm"]

    def chat(self, messages: list, tools: list | None = None) -> LLMReply:
        for provider in self.config["providers"]:
            reply = self._try_provider(provider, messages, tools)
            if reply is not None:
                return reply
        raise LLMUnavailableError("all LLM providers failed")

    def _try_provider(
        self, provider: dict, messages: list, tools: list | None
    ) -> LLMReply | None:
        name = provider["name"]
        key = os.environ.get(provider["api_key_env"])
        if not key:
            log.warning("%s: %s is not set, skipping", name, provider["api_key_env"])
            return None

        client = OpenAI(
            api_key=key,
            base_url=provider["base_url"],
            timeout=self.config["timeout_seconds"],
            max_retries=0,  # we do our own retries below
        )
        request = {
            "model": provider["model"],
            "messages": prepare_messages(
                messages, provider.get("thought_signatures", False)
            ),
            "max_tokens": self.config["max_tokens"],
        }
        if tools:
            request["tools"] = tools

        max_attempts = self.config["retry"]["max_attempts"]
        for attempt in range(1, max_attempts + 1):
            try:
                response = client.chat.completions.create(**request)
            except (APIConnectionError, APIStatusError) as exc:
                # Log the status or type only: error bodies may echo part of a key.
                reason = getattr(exc, "status_code", type(exc).__name__)
                log.warning(
                    "%s: attempt %d/%d failed (%s)", name, attempt, max_attempts, reason
                )
                if not is_retryable(exc) or attempt == max_attempts:
                    return None
                delay = self._delay(exc, attempt)
                if delay > self.config["retry"]["max_delay_seconds"]:
                    log.warning("%s: asked to wait %.0fs, too long", name, delay)
                    return None
                log.info("%s: retrying in %.1fs", name, delay)
                time.sleep(delay)
            else:
                tokens = response.usage.total_tokens if response.usage else 0
                log.info("answered by %s/%s, %d tokens", name, provider["model"], tokens)
                return LLMReply(
                    response.choices[0].message, name, provider["model"], tokens
                )
        return None

    def _delay(self, exc: Exception, attempt: int) -> float:
        requested = retry_after_seconds(exc)
        if requested is not None:
            return requested
        retry = self.config["retry"]
        ceiling = min(
            retry["max_delay_seconds"],
            retry["base_delay_seconds"] * 2 ** (attempt - 1),
        )
        return random.uniform(0, ceiling)