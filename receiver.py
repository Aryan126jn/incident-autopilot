"""Webhook receiver: turns a firing alert into one Telegram incident.

Runs in one process with the bot, because approvals live in memory.
"""
import asyncio
import hmac
import logging
import os
import time
from collections import deque
from collections.abc import Callable, Coroutine
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime, BaseModel, Field, ValidationError

from bot.message import safe
from bot.telegram_bot import IncidentBot, Pending, make_app, start, stop
from core.agent import trace
from core.audit import AuditLog, new_incident_id
from core.config import load_config
from core.diagnosis import parse_diagnosis
from core.identity import allowed_id
from core.live_state import get_deployment
from core.policy import load_policy
from core.postmortem import NoReportError, write_postmortem
from core.triage import investigate
from tools.kube import NAMESPACE, ToolError, check_name, shorten
from tools.registry import TRIAGE_TOOLS

LOG = logging.getLogger(__name__)
TOKEN_FILE = Path(".state/webhook-token")
AFTER_FIX_SECONDS = 60  # time for the alert to end after a verified fix
HOUR = 3600

# The only alert text the agent ever sees, worst symptom first. Text from the
# webhook itself is never passed on, so it cannot give the agent instructions.
SYMPTOMS = {
    "ShopServiceUnavailable": "no ready endpoint, so all requests to it fail",
    "ShopServiceDegraded": "fewer replicas are available than wanted",
    "ShopServiceRestarting": "pods keep restarting",
}


class Alert(BaseModel):
    status: Literal["firing", "resolved"]
    labels: dict[str, str]
    startsAt: AwareDatetime
    endsAt: AwareDatetime
    fingerprint: str = Field(pattern=r"^[0-9a-f]{1,32}$")


class Payload(BaseModel):
    """The parts of an Alertmanager webhook (version 4) that we use."""

    version: Literal["4"]
    alerts: list[Alert] = Field(min_length=1, max_length=20)


@dataclass
class Job:
    """One service that is being handled, from the alert to the last decision."""

    service: str
    symptom: str
    started: datetime
    audit: AuditLog
    item: Pending | None = None  # set once the incident is on the phone
    resolved: bool = False
    task: asyncio.Task | None = None


def check_labels(labels: dict) -> str:
    """Return the service name, or raise ValueError with the reason."""
    if labels.get("namespace") != NAMESPACE:
        raise ValueError("namespace is not allowed")
    if labels.get("alertname") not in SYMPTOMS:
        raise ValueError("unknown alert name")
    try:
        return check_name(labels.get("service"))
    except ToolError as exc:
        raise ValueError(str(exc)) from exc


class Receiver:
    def __init__(
        self,
        config: dict,
        policy: dict,
        incidents: IncidentBot,
        audit: AuditLog,
        token: str,
        replay: dict | None = None,
        clock: Callable = time.monotonic,
    ):
        self.config, self.policy = config, policy
        self.incidents = incidents
        self.audit = audit  # for events that belong to no incident
        self.token = token
        self.replay = replay
        self.clock = clock
        self.active = {}  # service -> Job
        self.last_audit = {}  # service -> audit log of its latest incident
        self.quiet_until = {}  # service -> no new incident before this time
        self.recent = deque()  # start times of triage runs in the last hour
        self.refused = {}  # reason -> time it was last logged
        self.one_at_a_time = asyncio.Lock()
        self.one_report_at_a_time = asyncio.Lock()
        self.background = set()

    # --- Refusing and ignoring --------------------------------------------

    def is_trusted(self, header: str) -> bool:
        # compare_digest takes the same time for any wrong token, so the time
        # it takes does not help anyone to guess.
        return hmac.compare_digest(header.encode(), f"Bearer {self.token}".encode())

    def refuse(self, status: int, reason: str) -> HTTPException:
        """Log each reason once a minute, so spam cannot fill the audit log."""
        now = self.clock()
        if now - self.refused.get(reason, -HOUR) >= 60:
            self.refused[reason] = now
            self.audit.record("blocked", "code", reason=reason, status=status)
        return HTTPException(status, reason)

    @staticmethod
    def ignore(audit: AuditLog, reason: str, service: str) -> None:
        service = shorten(service, 80)
        audit.record("alert_ignored", "code", reason=reason, service=service)
        trace(f"ALERT IGNORED  {service!r}: {reason}", "yellow")

    # --- Incoming alerts --------------------------------------------------

    def handle(self, payload: Payload) -> None:
        """Sort the alerts by service. Slow work continues in the background."""
        firing, resolved = {}, {}
        for alert in payload.alerts:
            try:
                service = check_labels(alert.labels)
            except ValueError as exc:
                self.ignore(self.audit, str(exc), alert.labels.get("service", ""))
                continue
            group = firing if alert.status == "firing" else resolved
            group.setdefault(service, []).append(alert)
        for service, alerts in firing.items():
            self.on_firing(service, alerts)
        for service, alerts in resolved.items():
            self.on_resolved(service, alerts, still_firing=service in firing)

    def on_firing(self, service: str, alerts: list) -> None:
        job = self.active.get(service)
        if job:
            self.ignore(job.audit, "an incident for it is already open", service)
            return
        if self.clock() < self.quiet_until.get(service, 0):
            self.ignore(
                self.last_audit[service], "its last incident closed recently", service
            )
            return
        names = {alert.labels["alertname"] for alert in alerts}
        worst = next(name for name in SYMPTOMS if name in names)
        audit = AuditLog(new_incident_id(), self.audit.path)
        for alert in alerts:
            audit.record(
                "alert_received",
                "code",
                alertname=alert.labels["alertname"],
                service=service,
                starts_at=alert.startsAt.isoformat(),
                fingerprint=alert.fingerprint,
            )
        started = min(alert.startsAt for alert in alerts)
        job = Job(service, SYMPTOMS[worst], started, audit)
        self.active[service] = job
        self.last_audit[service] = audit
        trace(f"\nALERT  {worst} {service} | incident {audit.incident_id}", "bold red")
        job.task = asyncio.create_task(self.run(job))

    def on_resolved(self, service: str, alerts: list, still_firing: bool) -> None:
        job = self.active.get(service)
        audit = job.audit if job else self.last_audit.get(service, self.audit)
        for alert in alerts:
            audit.record(
                "alert_resolved",
                "code",
                alertname=alert.labels["alertname"],
                service=service,
                ends_at=alert.endsAt.isoformat(),
                fingerprint=alert.fingerprint,
            )
        if still_firing:  # another alert for this service has not ended
            return
        trace(f"ALERT ENDED  {service}", "bold green")
        self.quiet_until.pop(service, None)
        if job is None:
            if service in self.last_audit:  # add the end time to its report
                self.in_background(self.write_report(self.last_audit[service]))
            return
        job.resolved = True
        if job.item:
            self.in_background(self.incidents.resolve(job.item))

    def in_background(self, work: Coroutine) -> None:
        task = asyncio.create_task(work)
        self.background.add(task)  # keeps the task alive until it ends
        task.add_done_callback(self.background.discard)

    # --- One incident -----------------------------------------------------

    def within_budget(self) -> bool:
        """Allow a limited number of triage runs per hour."""
        now = self.clock()
        while self.recent and now - self.recent[0] >= HOUR:
            self.recent.popleft()
        if len(self.recent) >= self.config["receiver"]["max_incidents_per_hour"]:
            return False
        self.recent.append(now)
        return True

    async def triage(self, job: Job) -> dict | None:
        """Return a diagnosis, or None when the alert is ignored."""
        async with self.one_at_a_time:
            reason = ""
            try:
                await asyncio.to_thread(get_deployment, job.service)
            except ToolError as exc:
                reason = f"service not usable: {exc}"
            if job.resolved:
                reason = "the alert ended before triage started"
            elif not reason and self.replay and self.replay["service"] != job.service:
                reason = "the replay file is about another service"
            elif not reason and not self.within_budget():
                reason = "too many incidents this hour"
            if reason:
                self.ignore(job.audit, reason, job.service)
                return None
            if self.replay:
                job.audit.record(
                    "incident_opened",
                    "code",
                    source="replay",
                    service=job.service,
                    symptom=job.symptom,
                )
                job.audit.record(
                    "diagnosis", "agent", status="replayed", diagnosis=self.replay
                )
                return self.replay
            return await asyncio.to_thread(
                investigate, self.config, job.audit, job.service, job.symptom
            )

    async def run(self, job: Job) -> None:
        outcome = ""
        try:
            diagnosis = await self.triage(job)
            if diagnosis is None:
                return
            if job.resolved:
                outcome = "resolved by itself"
                return
            job.item = await self.incidents.open(
                diagnosis, self.policy, job.audit, job.started
            )
            if job.resolved:  # it ended while the message was being sent
                await self.incidents.resolve(job.item)
            await job.item.done.wait()
        except asyncio.CancelledError:
            outcome = "stopped"
            raise
        # Broad on purpose: a person must hear about an alert we cannot handle.
        except Exception as exc:  # noqa: BLE001
            outcome = "error"
            LOG.error("Handling an alert failed: %s", type(exc).__name__)
            await self.incidents.send(
                f"⚠️ An alert fired for <b>{safe(job.service)}</b>, but the "
                "investigation failed. Please check it yourself."
            )
        finally:
            self.finish(job, outcome)
            if job.item or outcome:
                self.in_background(self.write_report(job.audit))

    async def write_report(self, audit: AuditLog) -> None:
        """Write the postmortem. A failure here must never touch an incident."""
        try:
            async with self.one_report_at_a_time:
                path = await asyncio.to_thread(
                    write_postmortem, audit.incident_id, audit.path
                )
            audit.record("postmortem_written", "code", file=path.name)
            trace(f"POSTMORTEM  {path}", "bold")
        except NoReportError:
            return
        # Broad on purpose: a broken report is only logged, never raised.
        except Exception as exc:  # noqa: BLE001
            LOG.error("Writing a postmortem failed: %s", type(exc).__name__)
            with suppress(Exception):
                audit.record("postmortem_failed", "code", reason=type(exc).__name__)

    def finish(self, job: Job, outcome: str) -> None:
        """Free the service, and stay quiet for a while if that makes sense."""
        self.active.pop(job.service, None)
        if job.item:
            outcome = job.item.outcome  # the bot already logged the end
        elif outcome and job.audit.incident_id not in self.incidents.pending:
            job.audit.record("incident_closed", "code", outcome=outcome)
        if outcome in ("", "resolved by itself"):
            return
        seconds = self.policy["approval"]["recheck_interval_seconds"]
        if outcome == "resolved":
            seconds = AFTER_FIX_SECONDS
        self.quiet_until[job.service] = self.clock() + seconds
        trace(f"CLOSED  {job.service}: {outcome}", "bold")

    async def stop(self) -> None:
        """Drop alerts still in triage. The bot closes the incidents it shows."""
        waiting = [job.task for job in self.active.values() if job.item is None]
        for task in waiting:
            task.cancel()
        await asyncio.gather(*waiting, return_exceptions=True)


# --- The web server -------------------------------------------------------


def read_token() -> str:
    token = TOKEN_FILE.read_text().strip() if TOKEN_FILE.exists() else ""
    if len(token) < 32:
        raise SystemExit("No webhook token. Run 'make monitoring-up' first.")
    return token


def load_replay() -> dict | None:
    """Read once at the start, so no request can choose or change the file."""
    path = os.environ.get("REPLAY_DIAGNOSIS", "")
    if not path:
        return None
    diagnosis, problems = parse_diagnosis(Path(path).read_text(), set(TRIAGE_TOOLS))
    if problems:
        raise SystemExit(f"{path} is not a valid diagnosis: {'; '.join(problems)}")
    # Shown on the phone and in the postmortem, so nobody takes it for a live run.
    diagnosis["symptom"] = f"REPLAY, no LLM used: {diagnosis['symptom']}"
    trace(f"REPLAY MODE  no LLM, using {path} for {diagnosis['service']}", "bold yellow")
    return diagnosis


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Start the bot with the web server, and stop both together."""
    config, policy = load_config(), load_policy()
    token, replay = read_token(), load_replay()
    allowed_id()  # stop early if the setting is wrong
    audit = AuditLog("receiver")
    telegram = make_app(config["telegram"])
    incidents = IncidentBot(telegram.bot, audit)
    receiver = Receiver(config, policy, incidents, audit, token, replay)
    app.state.receiver = receiver
    try:
        await start(telegram, incidents, config["telegram"])
        trace("READY  Waiting for alerts. Ctrl+C stops the receiver.", "bold green")
        yield
    finally:
        await receiver.stop()
        await stop(telegram, incidents)


# No API documentation pages: nobody needs them, so they are not served.
app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/healthz")
async def healthz(request: Request) -> JSONResponse:
    if request.app.state.receiver.incidents.broken.is_set():
        return JSONResponse({"status": "another bot uses the same token"}, 503)
    return JSONResponse({"status": "ok"})


@app.post("/alerts")
async def alerts(request: Request) -> dict:
    receiver = request.app.state.receiver
    if not receiver.is_trusted(request.headers.get("authorization", "")):
        raise receiver.refuse(401, "wrong or missing webhook token")
    limit = receiver.config["receiver"]["max_body_bytes"]
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > limit:
            raise receiver.refuse(413, "webhook body too large")
    try:
        payload = Payload.model_validate_json(body)
    except ValidationError:
        raise receiver.refuse(422, "not a valid Alertmanager payload") from None
    receiver.handle(payload)
    return {"status": "accepted"}


def main() -> None:
    logging.basicConfig(format="%(levelname)s %(message)s")
    settings = load_config()["receiver"]
    # Passing the app object, not its name, allows only one worker process.
    uvicorn.run(app, host=settings["host"], port=settings["port"])


if __name__ == "__main__":
    main()
