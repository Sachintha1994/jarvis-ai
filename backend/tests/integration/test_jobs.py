import asyncio
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import text, update

from app.database.session import Database
from app.models import Job, JobStatus, User
from app.repositories.jobs import JobRepository
from app.services.jobs import enqueue

pytestmark = pytest.mark.integration
LEASE = timedelta(seconds=60)


@pytest.fixture
async def user_id(database: Database) -> uuid.UUID:
    async with database.session() as session:
        user = User(email="owner@example.com", password_hash="!", display_name="Owner")
        session.add(user)
        await session.commit()
        return user.id


async def add_job(database: Database, user_id: uuid.UUID, key: str | None = None) -> uuid.UUID:
    async with database.session() as session:
        job_id = await enqueue(session, user_id=user_id, kind="test", payload={}, dedupe_key=key)
        await session.commit()
        return job_id


async def claim(database: Database, worker: uuid.UUID | None = None) -> Job | None:
    async with database.session() as session:
        job = await JobRepository(session).claim(worker or uuid.uuid4(), LEASE)
        await session.commit()
        return job


async def load(database: Database, job_id: uuid.UUID) -> Job:
    async with database.session() as session:
        return await session.get_one(Job, job_id)


async def let_lease_expire(database: Database, job_id: uuid.UUID, attempts: int = 1) -> None:
    async with database.session() as session:
        await session.execute(
            update(Job)
            .where(Job.id == job_id)
            .values(locked_until=text("now() - interval '1 second'"), attempts=attempts)
        )
        await session.commit()


async def test_same_dedupe_key_gives_the_same_job(database: Database, user_id: uuid.UUID) -> None:
    assert await add_job(database, user_id, "day-1") == await add_job(database, user_id, "day-1")
    assert await add_job(database, user_id) != await add_job(database, user_id)


async def test_each_job_goes_to_one_worker(database: Database, user_id: uuid.UUID) -> None:
    added = {await add_job(database, user_id) for _ in range(5)}
    claimed = await asyncio.gather(*(claim(database) for _ in range(8)))
    ids = [job.id for job in claimed if job is not None]
    assert len(ids) == len(set(ids)) == 5
    assert set(ids) == added


async def test_an_abandoned_job_is_taken_over_and_the_old_worker_is_ignored(
    database: Database, user_id: uuid.UUID
) -> None:
    job_id = await add_job(database, user_id)
    first = await claim(database)
    assert first is not None
    assert await claim(database) is None
    await let_lease_expire(database, job_id)
    second = await claim(database)
    assert second is not None
    assert second.attempts == 2

    async with database.session() as session:
        assert not await JobRepository(session).finish(first)
        assert await JobRepository(session).finish(second)
        await session.commit()
    assert (await load(database, job_id)).status == JobStatus.DONE


async def test_a_job_lost_on_its_last_attempt_is_marked_dead(
    database: Database, user_id: uuid.UUID
) -> None:
    job_id = await add_job(database, user_id)
    await claim(database)
    await let_lease_expire(database, job_id, attempts=5)
    assert await claim(database) is None
    async with database.session() as session:
        assert await JobRepository(session).bury_abandoned() == 1
        await session.commit()
    job = await load(database, job_id)
    assert (job.status, job.last_error) == (JobStatus.DEAD, "worker_lost")


async def test_a_deferred_job_keeps_its_attempts_and_waits(
    database: Database, user_id: uuid.UUID
) -> None:
    job_id = await add_job(database, user_id)
    job = await claim(database)
    assert job is not None
    async with database.session() as session:
        await JobRepository(session).reschedule(
            job, timedelta(hours=1), "token_limit", count_attempt=False
        )
        await session.commit()
    assert (await load(database, job_id)).attempts == 0
    assert await claim(database) is None
