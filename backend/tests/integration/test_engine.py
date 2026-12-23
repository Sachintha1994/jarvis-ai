"""The engine from job to finished action, on real PostgreSQL with a scripted model."""

import asyncio
import uuid
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from typing import Any

import httpx
import pytest
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError

from app.agents.engine_check import workflow as engine_check
from app.agents.engine_check.prompts import SAMPLES
from app.cli import queue_engine_check
from app.core.config import Settings
from app.database.session import Database
from app.graph.checkpointer import set_up_checkpointer
from app.graph.nodes import LLM_RETRY
from app.integrations.llm.base import LLMRejectedError, LLMUnavailableError
from app.models import Approval, AuditLog, Job, JobStatus, ProcessingLog
from app.services.approvals import ApprovalExecutor
from app.worker import Worker, build_worker
from tests.fakes import INVALID, ROUTINE, URGENT, ScriptedLLM

pytestmark = pytest.mark.integration


@pytest.fixture
async def engine(
    migrated_database: Settings, owner_id: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> Settings:
    await set_up_checkpointer(migrated_database)
    await set_up_checkpointer(migrated_database)  # Running it twice is harmless
    monkeypatch.setattr(engine_check, "LLM_RETRY", LLM_RETRY._replace(initial_interval=0.01))
    return migrated_database


@asynccontextmanager
async def worker_with(settings: Settings, llm: ScriptedLLM) -> AsyncIterator[Worker]:
    async with build_worker(settings, llm) as worker:
        yield worker


async def run_all(worker: Worker) -> int:
    count = 0
    while await worker.run_one():
        count += 1
    return count


async def rows(database: Database, model: type[Any]) -> Sequence[Any]:
    async with database.session() as session:
        return (await session.scalars(select(model).order_by(model.created_at))).all()


async def one(database: Database, model: type[Any]) -> Any:
    [row] = await rows(database, model)
    return row


async def sql(database: Database, statement: str) -> Any:
    async with database.engine.begin() as connection:
        result = await connection.execute(text(statement))
        return result.scalar() if result.returns_rows else None


async def make_jobs_due(database: Database) -> None:
    async with database.session() as session:
        await session.execute(update(Job).values(run_at=text("now()")))
        await session.commit()


async def actions_run(database: Database) -> int:
    logs = await rows(database, AuditLog)
    return sum(log.action == "engine_check.recorded" for log in logs)


async def decide(client: httpx.AsyncClient, approval_id: uuid.UUID, decision: str) -> int:
    response = await client.post(
        f"/api/v1/approvals/{approval_id}/decision", json={"decision": decision}
    )
    return response.status_code


async def test_a_routine_message_finishes_without_an_approval(
    engine: Settings, database: Database
) -> None:
    await queue_engine_check(engine, "routine")
    async with worker_with(engine, ScriptedLLM(ROUTINE)) as worker:
        assert await run_all(worker) == 1
    assert (await one(database, Job)).status == JobStatus.DONE
    assert await rows(database, Approval) == []
    assert await sql(database, "SELECT count(*) FROM langgraph.checkpoints") == 0
    log = await one(database, ProcessingLog)
    assert (log.outcome, log.input_tokens, log.prompt_version) == ("OK", 10, "engine-check-1")


async def test_an_approved_action_runs_once_after_a_worker_restart(
    engine: Settings, database: Database, client: httpx.AsyncClient
) -> None:
    await queue_engine_check(engine, "urgent")
    async with worker_with(engine, ScriptedLLM(URGENT)) as worker:
        await run_all(worker)
    approval = await one(database, Approval)
    assert approval.status == "PENDING"
    assert approval.payload == {"follow_up": "Confirm the demo"}
    assert await actions_run(database) == 0
    assert await sql(database, "SELECT count(*) FROM langgraph.checkpoints") > 0

    assert await decide(client, approval.id, "APPROVED") == 200
    assert await decide(client, approval.id, "REJECTED") == 409

    # A new worker with no answers left: finishing must not call the model again
    async with worker_with(engine, ScriptedLLM()) as worker:
        await run_all(worker)
        await sql(database, "UPDATE jobs SET status = 'QUEUED', attempts = 0")
        await run_all_scripted_again(worker, database)
    assert (await one(database, Approval)).status == "EXECUTED"
    assert await actions_run(database) == 1


async def run_all_scripted_again(worker: Worker, database: Database) -> None:
    """Deliver only the resume job a second time."""
    await sql(database, "UPDATE jobs SET status = 'DONE' WHERE kind = 'engine_check'")
    await run_all(worker)


@pytest.mark.parametrize("ending", ["REJECTED", "EXPIRED"])
async def test_without_approval_nothing_runs(
    engine: Settings, database: Database, client: httpx.AsyncClient, ending: str
) -> None:
    await queue_engine_check(engine, "urgent")
    async with worker_with(engine, ScriptedLLM(URGENT)) as worker:
        await run_all(worker)
        approval = await one(database, Approval)
        if ending == "REJECTED":
            assert await decide(client, approval.id, "REJECTED") == 200
        else:
            await sql(database, "UPDATE approvals SET expires_at = now() - interval '1 second'")
            assert await decide(client, approval.id, "APPROVED") == 409
        await worker.keep_house_once()
        await run_all(worker)
    assert (await one(database, Approval)).status == ending
    assert await actions_run(database) == 0
    assert all(job.status == JobStatus.DONE for job in await rows(database, Job))
    assert await sql(database, "SELECT count(*) FROM langgraph.checkpoints") == 0


async def test_housekeeping_expires_overdue_approvals(engine: Settings, database: Database) -> None:
    await queue_engine_check(engine, "urgent")
    async with worker_with(engine, ScriptedLLM(URGENT)) as worker:
        await run_all(worker)
        await sql(database, "UPDATE approvals SET expires_at = now() - interval '1 second'")
        await worker.keep_house_once()
        assert await run_all(worker) == 1
    assert (await one(database, Approval)).status == "EXPIRED"
    assert await actions_run(database) == 0


async def test_a_changed_payload_is_refused(
    engine: Settings, database: Database, client: httpx.AsyncClient
) -> None:
    await queue_engine_check(engine, "urgent")
    async with worker_with(engine, ScriptedLLM(URGENT)) as worker:
        await run_all(worker)
        approval = await one(database, Approval)
        await decide(client, approval.id, "APPROVED")
        await sql(database, """UPDATE approvals SET payload = '{"follow_up": "other"}'""")
        await run_all(worker)
    assert (await one(database, Approval)).status == "FAILED"
    assert await actions_run(database) == 0
    resume = next(job for job in await rows(database, Job) if job.kind == "resume_workflow")
    assert (resume.status, resume.last_error) == (JobStatus.DEAD, "approval_not_usable")


async def test_an_invalid_answer_is_repaired_once(engine: Settings, database: Database) -> None:
    await queue_engine_check(engine, "routine")
    llm = ScriptedLLM(INVALID, ROUTINE)
    async with worker_with(engine, llm) as worker:
        await run_all(worker)
    assert "urgency: missing" in llm.prompts[1].instructions
    assert [log.outcome for log in await rows(database, ProcessingLog)] == ["ERROR", "OK"]


async def test_a_second_invalid_answer_ends_the_run(engine: Settings, database: Database) -> None:
    await queue_engine_check(engine, "urgent")
    llm = ScriptedLLM(INVALID, INVALID)
    async with worker_with(engine, llm) as worker:
        await run_all(worker)
    assert llm.answers == []
    assert await rows(database, Approval) == []


async def test_a_short_outage_is_retried_within_the_job(
    engine: Settings, database: Database
) -> None:
    await queue_engine_check(engine, "routine")
    async with worker_with(engine, ScriptedLLM(LLMUnavailableError(), ROUTINE)) as worker:
        await run_all(worker)
    job = await one(database, Job)
    assert (job.status, job.attempts) == (JobStatus.DONE, 1)


async def test_a_long_outage_reschedules_the_job(engine: Settings, database: Database) -> None:
    await queue_engine_check(engine, "routine")
    outage = [LLMUnavailableError() for _ in range(3)]
    async with worker_with(engine, ScriptedLLM(*outage, ROUTINE)) as worker:
        await run_all(worker)
        job = await one(database, Job)
        assert (job.status, job.last_error) == (JobStatus.QUEUED, "llm_unavailable")
        await make_jobs_due(database)
        await run_all(worker)
    assert (await one(database, Job)).status == JobStatus.DONE


async def test_a_refused_request_is_not_retried(engine: Settings, database: Database) -> None:
    await queue_engine_check(engine, "routine")
    async with worker_with(engine, ScriptedLLM(LLMRejectedError("private detail"))) as worker:
        await run_all(worker)
    job = await one(database, Job)
    assert (job.status, job.last_error, job.attempts) == (JobStatus.DEAD, "llm_rejected", 1)


async def test_a_crash_after_saving_the_approval_does_not_duplicate_it(
    engine: Settings, database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    await queue_engine_check(engine, "urgent")
    real_request = ApprovalExecutor.request
    crashes = [True]

    async def request_then_crash(self: ApprovalExecutor, **values: Any) -> None:
        await real_request(self, **values)
        if crashes:
            crashes.pop()
            raise RuntimeError("process died here")

    monkeypatch.setattr(ApprovalExecutor, "request", request_then_crash)
    llm = ScriptedLLM(URGENT)
    async with worker_with(engine, llm) as worker:
        await run_all(worker)
        assert (await one(database, Job)).last_error == "RuntimeError"
        await make_jobs_due(database)
        await run_all(worker)
    assert (await one(database, Approval)).status == "PENDING"
    assert (await one(database, Job)).status == JobStatus.DONE
    assert len(llm.prompts) == 1


async def test_two_workers_cannot_run_the_same_workflow(
    engine: Settings, database: Database
) -> None:
    job_id = await queue_engine_check(engine, "routine")
    async with database.engine.connect() as other_worker:
        await other_worker.execute(
            text("SELECT pg_advisory_lock(hashtextextended(:thread, 0))"),
            {"thread": f"engine_check:{job_id}"},
        )
        async with worker_with(engine, ScriptedLLM(ROUTINE)) as worker:
            await run_all(worker)
            job = await one(database, Job)
            assert (job.status, job.last_error, job.attempts) == ("QUEUED", "thread_busy", 0)
            await other_worker.rollback()
            await other_worker.execute(text("SELECT pg_advisory_unlock_all()"))
            await make_jobs_due(database)
            await run_all(worker)
    assert (await one(database, Job)).status == JobStatus.DONE


async def test_the_token_limit_postpones_work(engine: Settings, database: Database) -> None:
    limited = engine.model_copy(update={"llm_daily_token_limit": 20})
    await queue_engine_check(engine, "routine")
    await queue_engine_check(engine, "routine")
    async with worker_with(limited, ScriptedLLM(ROUTINE, ROUTINE)) as worker:
        await run_all(worker)
    first, second = await rows(database, Job)
    assert first.status == JobStatus.DONE
    assert (second.status, second.last_error, second.attempts) == ("QUEUED", "token_limit", 0)


async def test_message_text_is_not_saved_anywhere(engine: Settings, database: Database) -> None:
    await queue_engine_check(engine, "urgent")
    async with worker_with(engine, ScriptedLLM(URGENT)) as worker:
        await run_all(worker)
    fragment = SAMPLES["urgent"][:30].encode().hex()
    for table in ("checkpoint_blobs", "checkpoint_writes"):
        found = await sql(
            database,
            f"SELECT count(*) FROM langgraph.{table} WHERE encode(blob, 'hex') LIKE '%{fragment}%'",  # noqa: S608
        )
        assert found == 0
    readable = await sql(
        database,
        "SELECT string_agg(checkpoint::text || metadata::text, '') FROM langgraph.checkpoints",
    )
    assert SAMPLES["urgent"][:30] not in readable


async def test_audit_entries_cannot_be_changed(engine: Settings, database: Database) -> None:
    await queue_engine_check(engine, "urgent")
    async with worker_with(engine, ScriptedLLM(URGENT)) as worker:
        await run_all(worker)
    for statement in (
        "UPDATE audit_logs SET action = 'x'",
        "DELETE FROM audit_logs",
        "TRUNCATE audit_logs",
    ):
        with pytest.raises(DBAPIError, match="append-only"):
            await sql(database, statement)


async def test_the_worker_loop_runs_jobs_and_stops_when_asked(
    engine: Settings, database: Database
) -> None:
    await queue_engine_check(engine, "routine")
    stop = asyncio.Event()
    async with worker_with(engine, ScriptedLLM(ROUTINE)) as worker:
        running = asyncio.create_task(worker.run(stop, concurrency=2))
        async with asyncio.timeout(10):
            while (await one(database, Job)).status != JobStatus.DONE:  # noqa: ASYNC110
                await asyncio.sleep(0.05)
            stop.set()
            await running


async def test_api_shows_approvals_and_jobs(
    engine: Settings, database: Database, client: httpx.AsyncClient
) -> None:
    job_id = await queue_engine_check(engine, "urgent")
    async with worker_with(engine, ScriptedLLM(URGENT)) as worker:
        await run_all(worker)
    [item] = (await client.get("/api/v1/approvals", params={"status": "PENDING"})).json()["items"]
    assert item["action_type"] == "RECORD_FOLLOW_UP"
    assert (await client.get(f"/api/v1/jobs/{job_id}")).json()["status"] == "DONE"
    assert (await client.get(f"/api/v1/jobs/{uuid.uuid4()}")).status_code == 404
    assert await decide(client, uuid.uuid4(), "APPROVED") == 404
    assert await decide(client, item["id"], "EXECUTED") == 422
