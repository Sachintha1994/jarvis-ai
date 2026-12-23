"""Background worker. Claims jobs from PostgreSQL and runs them. Start: python -m app.worker"""

import asyncio
import contextlib
import random
import signal
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path

import httpx2

from app.agents.assistant import workflow as assistant
from app.agents.briefing import workflow as daily_briefing
from app.agents.email import workflow as email_analysis
from app.agents.engine_check import workflow as engine_check
from app.agents.reply import workflow as reply_draft
from app.core.config import Settings, get_settings
from app.core.errors import DeferJobError, JobError, PermanentJobError
from app.core.logging import configure_logging, get_logger
from app.database.session import Database
from app.graph.checkpointer import open_pool
from app.graph.state import AgentState
from app.graph.workflow import RunStatus, WorkflowRunner
from app.integrations.imap.client import Connect, connect_with_tls
from app.integrations.llm.base import LLMClient
from app.integrations.llm.factory import make_llm_client
from app.integrations.mail import open_mail_http
from app.models import Job
from app.repositories.jobs import JobRepository
from app.services.actions import ActionRegistry
from app.services.alerts import AlertWatch
from app.services.approvals import RESUME_JOB, ApprovalExecutor
from app.services.assistant import REMEMBER, AssistantStore
from app.services.briefings import BriefingWriter
from app.services.delivery import BriefingDelivery
from app.services.drafts import DraftWriter
from app.services.email_analysis import EmailAnalysisStore
from app.services.llm import LLMService
from app.services.mail_sync import ANALYSIS_JOB, SYNC_JOB, MailSync
from app.services.mailboxes import DELIVERY_JOB, Mailboxes
from app.services.retention import Retention
from app.services.tasks import COMPLETE_TASK, CREATE_TASK

logger = get_logger(__name__)

POLL_SECONDS = 1.0
HOUSEKEEPING_SECONDS = 60.0
SHUTDOWN_SECONDS = 20.0
MAX_BACKOFF_SECONDS = 3600
# Docker checks that this file is fresh
HEARTBEAT_FILE = Path("/tmp/jarvis-worker-alive")  # noqa: S108

type AfterCommit = Callable[[], Awaitable[None]]
type Handler = Callable[[Job], Awaitable[AfterCommit | None]]


class UnknownJobError(PermanentJobError):
    code = "unknown_job"


def backoff(attempt: int) -> timedelta:
    """30 seconds, 1 minute, 2 minutes and so on, spread out so retries do not bunch up."""
    seconds = min(30 * 2 ** (attempt - 1), MAX_BACKOFF_SECONDS)
    return timedelta(seconds=seconds * random.uniform(0.8, 1.2))  # noqa: S311


class Worker:
    def __init__(
        self,
        database: Database,
        handlers: Mapping[str, Handler],
        approvals: ApprovalExecutor,
        mail: MailSync,
        briefings: BriefingWriter,
        delivery: BriefingDelivery,
        retention: Retention,
        alerts: AlertWatch,
        lease: timedelta,
    ) -> None:
        self._id = uuid.uuid4()
        self._database = database
        self._handlers = handlers
        self._approvals = approvals
        self._mail = mail
        self._briefings = briefings
        self._delivery = delivery
        self._retention = retention
        self._alerts = alerts
        self._lease = lease

    async def run(self, stop: asyncio.Event, concurrency: int) -> None:
        logger.info("worker_started", worker_id=str(self._id), concurrency=concurrency)
        loops = [asyncio.create_task(self._work(stop)) for _ in range(concurrency)]
        loops.append(asyncio.create_task(self._keep_house(stop)))
        stopping = asyncio.create_task(stop.wait())
        # A loop ends early only through a bug. Stop then, so Docker restarts the worker.
        await asyncio.wait([stopping, *loops], return_when=asyncio.FIRST_COMPLETED)
        stop.set()
        _, unfinished = await asyncio.wait(loops, timeout=SHUTDOWN_SECONDS)
        for task in unfinished:
            # Its lease runs out and another worker continues from the last saved step
            task.cancel()
        results = await asyncio.gather(*loops, return_exceptions=True)
        logger.info("worker_stopped", worker_id=str(self._id), unfinished=len(unfinished))
        for result in results:
            if isinstance(result, Exception):
                raise result

    async def run_one(self) -> bool:
        """Run the next due job. Returns False when there is none."""
        async with self._database.session() as session:
            job = await JobRepository(session).claim(self._id, self._lease)
            await session.commit()
        if job is None:
            return False
        log = logger.bind(job_id=str(job.id), kind=job.kind, attempt=job.attempts)
        after_commit: AfterCommit | None = None
        try:
            handler = self._handlers.get(job.kind)
            if handler is None:
                raise UnknownJobError(job.kind)
            async with self._renewing_lease(job):
                after_commit = await handler(job)
        except DeferJobError as exc:
            log.info("job_deferred", reason=exc.code, delay_seconds=exc.delay_seconds)
            delay, reason = timedelta(seconds=exc.delay_seconds), exc.code
            await self._settle(
                job, lambda jobs: jobs.reschedule(job, delay, reason, count_attempt=False)
            )
        except Exception as exc:
            # Only a code or type name is stored, because messages can quote private text
            code = exc.code if isinstance(exc, JobError) else type(exc).__name__
            if isinstance(exc, PermanentJobError) or job.attempts >= job.max_attempts:
                log.error("job_dead", error=code, exc_info=not isinstance(exc, JobError))
                await self._settle(job, lambda jobs: jobs.bury(job, code))
            else:
                log.warning("job_failed", error=code, exc_info=not isinstance(exc, JobError))
                delay = backoff(job.attempts)
                await self._settle(
                    job, lambda jobs: jobs.reschedule(job, delay, code, count_attempt=True)
                )
        else:
            if await self._settle(job, lambda jobs: jobs.finish(job)):
                log.info("job_done")
                if after_commit is not None:
                    await after_commit()
        return True

    async def keep_house_once(self) -> None:
        expired = await self._approvals.expire_overdue()
        async with self._database.session() as session:
            buried = await JobRepository(session).bury_abandoned()
            await session.commit()
        syncs = await self._mail.queue_due()
        samples = await self._mail.read_samples_again()
        briefing = await self._briefings.queue_due()
        delivery = await self._delivery.queue_due()
        removed = await self._retention.clean()
        alerts = await self._alerts.collect()
        if any((expired, buried, syncs, samples, briefing, delivery, removed, alerts)):
            logger.info(
                "housekeeping",
                approvals_expired=expired,
                jobs_buried=buried,
                syncs_queued=syncs,
                samples_queued=samples,
                briefing_queued=briefing,
                briefing_email_queued=delivery,
                old_records_deleted=removed,
                alerts_added=alerts,
            )

    async def _settle(self, job: Job, change: Callable[[JobRepository], Awaitable[bool]]) -> bool:
        async with self._database.session() as session:
            still_ours = await change(JobRepository(session))
            await session.commit()
        if not still_ours:
            logger.warning("job_lease_lost", job_id=str(job.id))
        return still_ours

    @asynccontextmanager
    async def _renewing_lease(self, job: Job) -> AsyncIterator[None]:
        async def renew() -> None:
            while True:
                await asyncio.sleep(self._lease.total_seconds() / 3)
                try:
                    async with self._database.session() as session:
                        await JobRepository(session).renew(job, self._lease)
                        await session.commit()
                except Exception as exc:
                    logger.warning("lease_renewal_failed", error=type(exc).__name__)

        task = asyncio.create_task(renew())
        try:
            yield
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    async def _work(self, stop: asyncio.Event) -> None:
        while not stop.is_set():
            try:
                worked = await self.run_one()
            except Exception as exc:
                # The database is away. Keep trying rather than losing the worker.
                logger.warning("worker_loop_error", error=type(exc).__name__)
                worked = False
            if not worked:
                await _wait(stop, POLL_SECONDS)

    async def _keep_house(self, stop: asyncio.Event) -> None:
        next_run = 0.0
        clock = asyncio.get_running_loop().time
        while not stop.is_set():
            HEARTBEAT_FILE.touch()  # noqa: ASYNC240 - in memory, takes microseconds
            if clock() >= next_run:
                next_run = clock() + HOUSEKEEPING_SECONDS
                try:
                    await self.keep_house_once()
                except Exception as exc:
                    logger.warning("housekeeping_error", error=type(exc).__name__)
            await _wait(stop, 5)


async def _wait(stop: asyncio.Event, seconds: float) -> None:
    with contextlib.suppress(TimeoutError):
        async with asyncio.timeout(seconds):
            await stop.wait()


def build_handlers(
    runner: WorkflowRunner,
    approvals: ApprovalExecutor,
    mail: MailSync,
    delivery: BriefingDelivery,
    drafts: DraftWriter,
) -> dict[str, Handler]:
    def clean_up(status: RunStatus, thread_id: str) -> AfterCommit | None:
        """Finished state is deleted, but only after the job is marked done."""
        if status is RunStatus.WAITING:
            return None
        return lambda: runner.forget(thread_id)

    async def run_engine_check(job: Job) -> AfterCommit | None:
        state: AgentState = {"user_id": str(job.user_id), "subject_id": job.payload["sample"]}
        status = await runner.start(engine_check.NAME, job.id, state, job.id)
        return clean_up(status, f"{engine_check.NAME}:{job.id}")

    async def resume_workflow(job: Job) -> AfterCommit | None:
        approval_id, thread_id = job.payload["approval_id"], job.payload["thread_id"]
        decision = await approvals.decision_for(uuid.UUID(approval_id), job.user_id)
        status = await runner.resume(thread_id, approval_id, decision, job.id)
        return clean_up(status, thread_id)

    async def sync_mail(job: Job) -> None:
        await mail.run(uuid.UUID(job.payload["account_id"]))

    async def analyse_email(job: Job) -> AfterCommit | None:
        email_id = job.payload["email_id"]
        state: AgentState = {"user_id": str(job.user_id), "subject_id": email_id}
        status = await runner.start(email_analysis.NAME, uuid.UUID(email_id), state, job.id)
        return clean_up(status, f"{email_analysis.NAME}:{email_id}")

    async def write_reply(job: Job) -> AfterCommit | None:
        request_id = job.payload["request_id"]
        if not await drafts.still_wanted(uuid.UUID(request_id), job.user_id):
            return None
        state: AgentState = {"user_id": str(job.user_id), "subject_id": request_id}
        status = await runner.start(reply_draft.NAME, uuid.UUID(request_id), state, job.id)
        return clean_up(status, f"{reply_draft.NAME}:{request_id}")

    async def answer_question(job: Job) -> AfterCommit | None:
        message_id = job.payload["message_id"]
        state: AgentState = {"user_id": str(job.user_id), "subject_id": message_id}
        status = await runner.start(assistant.NAME, uuid.UUID(message_id), state, job.id)
        return clean_up(status, f"{assistant.NAME}:{message_id}")

    async def write_briefing(job: Job) -> AfterCommit | None:
        state: AgentState = {"user_id": str(job.user_id), "subject_id": job.payload["day"]}
        status = await runner.start(daily_briefing.NAME, job.id, state, job.id)
        return clean_up(status, f"{daily_briefing.NAME}:{job.id}")

    async def email_briefing(job: Job) -> None:
        await delivery.run(job.user_id, date.fromisoformat(job.payload["day"]))

    return {
        engine_check.NAME: run_engine_check,
        RESUME_JOB: resume_workflow,
        SYNC_JOB: sync_mail,
        ANALYSIS_JOB: analyse_email,
        reply_draft.NAME: write_reply,
        assistant.NAME: answer_question,
        daily_briefing.NAME: write_briefing,
        DELIVERY_JOB: email_briefing,
    }


@asynccontextmanager
async def build_worker(
    settings: Settings,
    llm_client: LLMClient | None = None,
    mail_transport: httpx2.AsyncBaseTransport | None = None,
    connect_imap: Connect = connect_with_tls,
) -> AsyncIterator[Worker]:
    """Connect everything the worker needs. Tests pass their own model client and mail services."""
    database = Database(settings)
    try:
        async with (
            # Each running job holds one connection for its lock and needs others for its state
            open_pool(settings, max_size=settings.worker_concurrency * 2 + 1) as pool,
            open_mail_http(mail_transport) as http,
        ):
            llm = LLMService(
                database,
                llm_client or make_llm_client(settings),
                daily_token_limit=settings.llm_daily_token_limit,
                max_content_chars=settings.llm_max_content_chars,
                allow_real_content=settings.may_send_real_messages_to_llm,
            )
            actions = ActionRegistry(
                engine_check.RECORD_FOLLOW_UP, CREATE_TASK, COMPLETE_TASK, REMEMBER
            )
            approvals = ApprovalExecutor(database, actions)
            briefings = BriefingWriter(database)
            drafts = DraftWriter(database)
            runner = WorkflowRunner(
                pool,
                {
                    engine_check.NAME: engine_check.build(llm, approvals),
                    email_analysis.NAME: email_analysis.build(llm, EmailAnalysisStore(database)),
                    reply_draft.NAME: reply_draft.build(llm, drafts),
                    assistant.NAME: assistant.build(llm, approvals, AssistantStore(database)),
                    daily_briefing.NAME: daily_briefing.build(llm, briefings),
                },
            )
            mailboxes = Mailboxes(database, settings, http, connect_imap)
            mail = MailSync(database, settings, mailboxes)
            delivery = BriefingDelivery(database, mailboxes)
            yield Worker(
                database,
                build_handlers(runner, approvals, mail, delivery, drafts),
                approvals,
                mail,
                briefings,
                delivery,
                Retention(database),
                AlertWatch(database),
                timedelta(seconds=settings.job_lease_seconds),
            )
    finally:
        await database.close()


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signal_number in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(signal_number, stop.set)
    async with build_worker(settings) as worker:
        await worker.run(stop, settings.worker_concurrency)


if __name__ == "__main__":
    asyncio.run(main())
