"""A fake phone: records what the bot sends, and taps or types for a person."""
import asyncio
from types import SimpleNamespace

from telegram.error import BadRequest

from bot.telegram_bot import IncidentBot

OWNER = (111, 111, "private")  # user id, chat id, chat type


class FakeTelegram:
    def __init__(self):
        self.sent, self.edits, self.removed, self.answers = [], [], [], []
        self.down = False

    def check(self) -> None:
        if self.down:
            raise BadRequest("fake failure")

    async def send_message(self, **options):
        self.check()
        self.sent.append(options)
        return SimpleNamespace(message_id=100 + len(self.sent))

    async def edit_message_text(self, **options):
        self.check()
        self.edits.append(options)

    async def edit_message_reply_markup(self, **options):
        self.check()
        self.removed.append(options["message_id"])

    async def answer_callback_query(self, _query_id, **options):
        self.check()
        self.answers.append(options["text"])


class Phone:
    def __init__(self, audit):
        self.telegram = FakeTelegram()
        self.bot = IncidentBot(self.telegram, audit)
        self.item = None

    async def open(self, diagnosis, policy, audit) -> None:
        self.item = await self.bot.open(diagnosis, policy, audit)

    @property
    def last_text(self) -> str:
        return self.telegram.sent[-1]["text"]

    @staticmethod
    def update(sender: tuple, **parts):
        user, chat, kind = sender
        return SimpleNamespace(
            effective_user=SimpleNamespace(id=user),
            effective_chat=SimpleNamespace(id=chat, type=kind),
            **parts,
        )

    async def tap(self, action, message_id=None, sender=OWNER, incident="") -> None:
        query = SimpleNamespace(
            id="query",
            data=f"{incident or self.item.incident_id}|{action}",
            message=SimpleNamespace(message_id=message_id or self.item.message_id),
        )
        await self.bot.on_button(self.update(sender, callback_query=query))

    async def write(self, text, sender=OWNER) -> None:
        message = SimpleNamespace(text=text)
        await self.bot.on_text(self.update(sender, effective_message=message))

    async def wait(self) -> str:
        await asyncio.wait_for(self.item.done.wait(), 10)
        return self.item.outcome
