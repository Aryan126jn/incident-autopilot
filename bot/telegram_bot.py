"""Telegram bot: shows an incident, takes the decision, runs the approved fix."""
import asyncio
import logging
import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import partial

from telegram import (
    ForceReply,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LinkPreviewOptions,
    Update,
)
from telegram.constants import ParseMode
from telegram.error import BadRequest, Conflict, Forbidden, TelegramError
from telegram.ext import Application, CallbackQueryHandler, MessageHandler, filters

from bot.message import build_details, build_message, bullets, buttons, code, safe
from core.approval import (
    ApprovalError,
    approve_in_telegram,
    describe_action,
    utc_now,
)
from core.audit import AuditLog
from core.duration import how_long
from core.identity import TelegramUser, allowed_id, is_allowed
from core.recommend import (
    CustomValueError,
    Recommendation,
    recheck_text,
    recommend,
)
from core.remediate import log_proposal
from core.verifier import verify
from tools.kube import ToolError
from tools.write import execute

LOG = logging.getLogger(__name__)
# At INFO level this library logs full URLs, and those contain the bot token.
logging.getLogger("httpx").setLevel(logging.WARNING)

NO_PREVIEW = LinkPreviewOptions(is_disabled=True)
MAIN_BUTTONS = {"apply", "custom", "details", "reject"}
CONFIRM_BUTTONS = {"confirm", "cancel"}
MAX_CONFLICTS = 3
MAX_STRANGERS = 100


@dataclass
class Pending:
    """One incident. Kept in memory only, so a restart cancels it."""

    diagnosis: dict
    policy: dict
    audit: AuditLog
    proposal: Recommendation
    duration: str
    deadline: datetime
    state: str = "open"  # open -> working -> closed, or open -> closed
    outcome: str = ""
    message_id: int | None = None
    changed: Recommendation | None = None  # custom value waiting for Confirm
    confirm_id: int | None = None  # the message that shows that value
    done: asyncio.Event = field(default_factory=asyncio.Event)
    tasks: list = field(default_factory=list)

    @property
    def incident_id(self) -> str:
        return self.audit.incident_id


def read_user(update: Update) -> TelegramUser | None:
    user, chat = update.effective_user, update.effective_chat
    if user is None or chat is None:
        return None
    return TelegramUser(user.id, chat.id, chat.type)


def keyboard(incident_id: str, rows: tuple) -> InlineKeyboardMarkup | None:
    """Buttons carry the incident id and a code, never a value."""
    if not rows:
        return None
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(label, callback_data=f"{incident_id}|{action}")
                for label, action in row
            ]
            for row in rows
        ]
    )


def no_change(item: Pending) -> str:
    return f"Nothing was changed. {recheck_text(item.policy)}"


class IncidentBot:
    def __init__(self, bot, audit: AuditLog):
        self.bot = bot
        self.audit = audit  # for events that belong to no open incident
        self.pending = {}
        self.typing_for = ""  # incident that waits for a typed value
        self.strangers = set()
        self.conflicts = 0
        self.broken = asyncio.Event()  # set when another bot uses our token

    # --- Talking to Telegram ----------------------------------------------

    async def attempt(self, call: Callable, tries: int = 3):
        """Call Telegram. A failure is logged and returns None, never raises."""
        for number in range(tries):
            try:
                return await call()
            except (BadRequest, Forbidden) as exc:  # trying again cannot help
                LOG.warning("Telegram refused a request: %s", type(exc).__name__)
                return None
            except TelegramError as exc:
                LOG.warning("Telegram problem: %s", type(exc).__name__)
                if number < tries - 1:
                    await asyncio.sleep(2)
        return None

    async def send(self, text: str, markup=None):
        return await self.attempt(
            lambda: self.bot.send_message(
                chat_id=allowed_id(),
                text=text,
                parse_mode=ParseMode.HTML,
                link_preview_options=NO_PREVIEW,
                reply_markup=markup,
            )
        )

    async def show(self, item: Pending, footer: str) -> None:
        """Update the incident message. This also removes its buttons."""
        text = self.main_text(item, footer)
        await self.attempt(
            lambda: self.bot.edit_message_text(
                chat_id=allowed_id(),
                message_id=item.message_id,
                text=text,
                parse_mode=ParseMode.HTML,
                link_preview_options=NO_PREVIEW,
                reply_markup=None,
            )
        )

    async def remove_buttons(self, message_id: int | None) -> None:
        if message_id is not None:
            await self.attempt(
                lambda: self.bot.edit_message_reply_markup(
                    chat_id=allowed_id(), message_id=message_id, reply_markup=None
                )
            )

    async def answer(self, query, text: str = "") -> None:
        """Every tap needs an answer, or the button keeps spinning."""
        await self.attempt(
            lambda: self.bot.answer_callback_query(
                query.id, text=text or None, show_alert=bool(text)
            ),
            tries=1,
        )

    @staticmethod
    def main_text(item: Pending, footer: str) -> str:
        footer = f"Incident {item.incident_id}. {footer}".strip()
        found = item.diagnosis["fault_found"]
        return build_message(item.proposal, item.duration, footer, found)

    # --- Opening and closing an incident ----------------------------------

    async def open(
        self,
        diagnosis: dict,
        policy: dict,
        audit: AuditLog,
        alert_started: datetime | None = None,
    ) -> Pending:
        """Send the incident. With a fix, it then waits for a decision."""
        proposal = await asyncio.to_thread(recommend, diagnosis, policy)
        duration = await asyncio.to_thread(how_long, proposal.service, alert_started)
        log_proposal(proposal, audit)
        ttl = policy["approval"]["ttl_seconds"]
        deadline = utc_now() + timedelta(seconds=ttl)
        item = Pending(diagnosis, policy, audit, proposal, duration, deadline)
        self.pending[item.incident_id] = item

        footer = ""
        if proposal.action:
            footer = f"Expires after {ttl // 60} min with no action."
        message = await self.send(
            self.main_text(item, footer),
            keyboard(item.incident_id, buttons(proposal)),
        )
        if message is None:
            self.close(item, "not delivered")
        elif not proposal.action:
            nothing_wrong = diagnosis["recommended_action_type"] == "none"
            self.close(item, "no fault" if nothing_wrong else "escalated")
        else:
            item.message_id = message.message_id
            item.tasks.append(asyncio.create_task(self.expire_later(item, ttl)))
        return item

    def close(self, item: Pending, outcome: str) -> None:
        item.state, item.outcome = "closed", outcome
        if self.typing_for == item.incident_id:
            self.typing_for = ""
        self.pending.pop(item.incident_id, None)
        item.done.set()
        item.audit.record("incident_closed", "code", outcome=outcome)

    async def finish(
        self, item: Pending, outcome: str, footer: str, actor: str, **details
    ) -> None:
        """End an open incident without changing anything in the cluster."""
        item.state = "closed"  # first, so no other tap can act on it
        try:
            item.audit.record("approval", actor, result=outcome, **details)
            await self.remove_buttons(item.confirm_id)
            await self.show(item, footer)
        finally:
            self.close(item, outcome)

    async def expire(self, item: Pending) -> None:
        if item.state == "open":
            footer = f"⌛ Expired: no action taken. {no_change(item)}"
            await self.finish(item, "expired", footer, "code")

    async def resolve(self, item: Pending) -> None:
        """The alert ended before a decision, so old buttons must go."""
        if item.state == "open":
            footer = "✅ Resolved by itself: the alert ended. Nothing was changed."
            await self.finish(item, "resolved by itself", footer, "code")

    async def expire_later(self, item: Pending, seconds: float) -> None:
        await asyncio.sleep(seconds)
        await self.expire(item)

    async def withdraw_all(self) -> None:
        """Before stopping: cancel open incidents, let a running fix finish."""
        for item in list(self.pending.values()):
            if item.state == "open":
                footer = (
                    "⏹ The bot was stopped. Nothing was changed, and no "
                    "alert is handled until it runs again."
                )
                await self.finish(item, "stopped", footer, "code")
            else:
                print("A fix is running. Waiting for it to finish...")
                await item.done.wait()

    # --- Button taps ------------------------------------------------------

    def note_stranger(self, user: TelegramUser | None) -> None:
        """Log each unknown sender once, so spam cannot fill the audit log."""
        if user in self.strangers or len(self.strangers) >= MAX_STRANGERS:
            return
        self.strangers.add(user)
        self.audit.record(
            "blocked",
            "code",
            reason="ignored an update from an unauthorised sender",
            sender=str(user),
        )

    def find_problem(
        self, item: Pending | None, action: str, message_id: int | None
    ) -> str:
        """Why this tap must be refused, or an empty text if it is fine."""
        if item is None:
            return "This incident is closed or unknown. Nothing was done."
        if item.state != "open":
            return "A decision was already made. Nothing more was done."
        if utc_now() >= item.deadline:
            return "This incident has expired. Nothing was changed."
        if action not in MAIN_BUTTONS | CONFIRM_BUTTONS:
            return "Unknown button. Nothing was done."
        current = item.confirm_id if action in CONFIRM_BUTTONS else item.message_id
        if message_id is None or message_id != current:
            return "This button is out of date. Use the newest message."
        if action == "custom" and not item.proposal.action.field:
            return "This kind of fix has no custom value."
        return ""

    async def on_button(self, update: Update, _context=None) -> None:
        query, user = update.callback_query, read_user(update)
        if not is_allowed(user):
            self.note_stranger(user)
            return
        incident_id, _, action = (query.data or "").partition("|")
        message_id = getattr(query.message, "message_id", None)
        item = self.pending.get(incident_id)
        problem = self.find_problem(item, action, message_id)
        if problem:
            audit = item.audit if item else self.audit
            audit.record("blocked", "code", reason=problem, button=query.data)
            await self.answer(query, problem)
            if item is None:
                await self.remove_buttons(message_id)
            elif utc_now() >= item.deadline:
                await self.expire(item)
            return

        # The state changes before the first "await", so a double tap acts once.
        if action in ("apply", "confirm"):
            chosen = item.proposal if action == "apply" else item.changed
            self.start_fix(item, chosen, user)
            await self.answer(query)
        elif action == "reject":
            item.state = "closed"
            await self.answer(query)
            person = f"telegram:{user.user_id}"
            footer = f"❌ Rejected. {no_change(item)}"
            await self.finish(item, "rejected", footer, "human", by=person)
        elif action == "details":
            await self.answer(query)
            await self.send(build_details(item.proposal))
        elif action == "custom":
            self.typing_for = item.incident_id
            await self.answer(query)
            await self.ask_value(item)
        else:
            await self.answer(query)
            await self.remove_buttons(item.confirm_id)
            item.changed = item.confirm_id = None
            await self.send(
                "Cancelled, nothing was changed. "
                "The buttons on the incident message still work."
            )

    # --- Custom value -----------------------------------------------------

    async def ask_value(self, item: Pending) -> None:
        proposal = item.proposal
        name = proposal.action.field.replace("_", " ")
        await self.send(
            f"Type the new {name} for <b>{safe(proposal.service)}</b>.\n"
            f"Allowed: {safe(proposal.minimum_safe)} to "
            f"{safe(proposal.maximum_safe)}. "
            f"Example: {safe(proposal.recommended)}",
            ForceReply(),
        )

    async def on_text(self, update: Update, _context=None) -> None:
        user = read_user(update)
        if not is_allowed(user):
            self.note_stranger(user)
            return
        item = self.pending.get(self.typing_for)
        if item is None or item.state != "open":
            await self.send("No incident is waiting for a value. Use the buttons.")
            return
        if utc_now() >= item.deadline:
            await self.expire(item)
            return

        typed = (update.effective_message.text or "").strip() or "empty"
        try:
            changed = await asyncio.to_thread(
                recommend, item.diagnosis, item.policy, typed
            )
        except CustomValueError as exc:
            item.audit.record("blocked", "code", reason=str(exc), typed=typed)
            await self.send(
                f"🚫 <b>Refused:</b> {safe(str(exc))}.\n"
                f"Allowed: {safe(item.proposal.minimum_safe)} to "
                f"{safe(item.proposal.maximum_safe)}. Type another value."
            )
            return
        except ToolError:
            await self.send("The cluster could not be read. Type the value again.")
            return
        if item.state != "open":  # it expired while we were calculating
            return
        log_proposal(changed, item.audit)
        if not changed.action:
            item.proposal = changed
            footer = "The cluster changed, so there is no safe fix any more."
            await self.show(item, footer)
            self.close(item, "escalated")
            return
        await self.ask_confirm(item, changed)

    async def ask_confirm(self, item: Pending, changed: Recommendation) -> None:
        """Repeat the exact action. Only its Confirm button can start it."""
        await self.remove_buttons(item.confirm_id)
        item.changed, item.confirm_id = changed, None
        text = "\n".join(
            [
                "<b>Confirm this exact change</b>",
                safe(describe_action(changed.action)),
                f"• Now: {safe(changed.current)}",
                f"• Recommended was: {safe(changed.recommended)}",
                "",
                "<b>If confirmed</b>",
                *bullets(changed.if_approved),
                "",
                "Nothing happens until you tap Confirm.",
            ]
        )
        rows = ((("✅ Confirm", "confirm"), ("❌ Cancel", "cancel")),)
        message = await self.send(text, keyboard(item.incident_id, rows))
        if message is not None:
            item.confirm_id = message.message_id
            self.typing_for = ""

    # --- Applying the approved fix ----------------------------------------

    def start_fix(self, item: Pending, chosen: Recommendation, user) -> None:
        """Run in the background, so the bot keeps answering meanwhile."""
        item.state, item.proposal = "working", chosen
        item.tasks.append(asyncio.create_task(self.run_fix(item, user)))

    async def run_fix(self, item: Pending, user: TelegramUser) -> None:
        outcome = "error"
        result = "❗ Unexpected problem. Check the cluster yourself."
        try:
            outcome, result = await self.apply_and_verify(item, user)
        except ApprovalError as exc:
            outcome, result = "blocked", f"🚫 Blocked: {exc}."
        # Broad on purpose: the person must always hear how it ended.
        except Exception as exc:  # noqa: BLE001
            LOG.error("The fix stopped unexpectedly: %s", type(exc).__name__)
        try:
            await self.show(item, result)
            lines = [f"<b>{safe(item.proposal.service)}</b>", safe(result, 1000)]
            if outcome in ("failed", "not recovered", "error"):
                lines.append(f"To go back: {code(item.proposal.rollback_plan)}")
            # A new message, because edits make no sound on the phone.
            await self.send("\n".join(lines))
        finally:
            self.close(item, outcome)

    async def apply_and_verify(self, item: Pending, user: TelegramUser) -> tuple:
        """Return (outcome, text for the person)."""
        action = item.proposal.action
        approval = approve_in_telegram(action, item.deadline, item.audit, user)
        if approval is None:
            return "expired", f"⌛ Expired. {no_change(item)}"
        approved, since = time.monotonic(), utc_now()
        await self.remove_buttons(item.confirm_id)
        await self.show(item, "⏳ Approved. Applying the change...")

        # kubectl and the health check block, so they run in a worker thread.
        result = await asyncio.to_thread(
            execute, action, approval, item.diagnosis, item.audit
        )
        if not result.done:
            if result.before:
                return "failed", f"❗ {result.message}"
            return "blocked", f"🚫 Not applied: {result.message}. Nothing was changed."

        minutes = item.policy["verifier"]["timeout_seconds"] // 60
        await self.show(item, f"🔄 Applied. Checking recovery, up to {minutes} min...")
        waited = time.monotonic() - approved
        memory_container = action.container if action.field == "memory_limit" else ""
        check = await asyncio.to_thread(
            partial(
                verify,
                action.name,
                since,
                item.policy,
                item.audit,
                memory_container=memory_container,
            )
        )
        reasons = "; ".join(check.reasons)
        if check.passed:
            seconds = waited + check.seconds_to_healthy
            text = f"✅ Recovered {seconds:.0f}s after approval. Checked: {reasons}."
            return "resolved", text
        return "not recovered", f"❌ Not recovered: {reasons}. Nothing else is tried."

    # --- Errors -----------------------------------------------------------

    def on_poll_error(self, exc: TelegramError) -> None:
        if not isinstance(exc, Conflict):
            LOG.warning("Telegram connection problem: %s", type(exc).__name__)
            return
        self.conflicts += 1
        if self.conflicts >= MAX_CONFLICTS:
            self.broken.set()

    async def on_error(self, _update, context) -> None:
        # The type only: a full error text could contain the token.
        LOG.error("Error while handling a tap: %s", type(context.error).__name__)


# --- Running it -----------------------------------------------------------


def make_app(settings: dict) -> Application:
    seconds = settings["request_timeout_seconds"]
    return (
        Application.builder()
        .token(os.environ["TELEGRAM_BOT_TOKEN"])
        .job_queue(None)
        .connect_timeout(seconds)
        .read_timeout(seconds)
        .build()
    )


async def start(app: Application, incidents: IncidentBot, settings: dict) -> None:
    """Start polling next to other async code, such as a web server."""
    app.add_handler(CallbackQueryHandler(incidents.on_button))
    app.add_handler(MessageHandler(filters.ALL, incidents.on_text))
    app.add_error_handler(incidents.on_error)
    await app.initialize()
    await app.start()
    await app.updater.start_polling(
        timeout=settings["poll_timeout_seconds"],
        allowed_updates=["message", "callback_query"],
        drop_pending_updates=True,  # taps from before the start do not count
        error_callback=incidents.on_poll_error,
    )


async def stop(app: Application, incidents: IncidentBot) -> None:
    await incidents.withdraw_all()
    if app.updater.running:
        await app.updater.stop()
    if app.running:
        await app.stop()
    await app.shutdown()
