"""Decide whether a Telegram user may act. Anything unclear means no."""
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class TelegramUser:
    """Who pressed or typed, taken from the Telegram update."""

    user_id: int
    chat_id: int
    chat_type: str


def allowed_id() -> int:
    """In a private chat, the chat id and the user id are the same number."""
    try:
        value = int(os.environ.get("TELEGRAM_CHAT_ID", ""))
    except ValueError:
        value = 0
    if value <= 0:  # groups have negative ids
        raise ValueError("TELEGRAM_CHAT_ID must be the id of a private chat")
    return value


def is_allowed(user: TelegramUser | None) -> bool:
    if not isinstance(user, TelegramUser):
        return False
    try:
        allowed = allowed_id()
    except ValueError:
        return False
    return (
        user.chat_type == "private"
        and user.chat_id == allowed
        and user.user_id == allowed
    )
