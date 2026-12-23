"""Starts and resumes workflows. A thread ID names one run and its saved state."""

import os
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from enum import StrEnum
from typing import Any
from uuid import UUID

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph.state import CompiledStateGraph, StateGraph
from langgraph.types import Command
from psycopg import AsyncConnection
from psycopg.rows import DictRow
from psycopg_pool import AsyncConnectionPool

from app.core.errors import DeferJobError, PermanentJobError
from app.core.logging import get_logger
from app.graph.checkpointer import make_checkpointer
from app.graph.state import AgentState, RunContext

# Traces would send state and prompts to a third party
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"

logger = get_logger(__name__)

type Builder = StateGraph[AgentState, RunContext, AgentState, AgentState]
type Compiled = CompiledStateGraph[AgentState, RunContext, AgentState, AgentState]


class RunStatus(StrEnum):
    FINISHED = "FINISHED"
    WAITING = "WAITING"


class UnknownWorkflowError(PermanentJobError):
    code = "unknown_workflow"


class ThreadBusyError(DeferJobError):
    """Another worker is running this thread."""

    code = "thread_busy"


class WorkflowRunner:
    def __init__(
        self,
        pool: AsyncConnectionPool[AsyncConnection[DictRow]],
        workflows: Mapping[str, Builder],
    ) -> None:
        self._pool = pool
        self._checkpointer: AsyncPostgresSaver = make_checkpointer(pool)
        self._workflows: dict[str, Compiled] = {
            name: builder.compile(checkpointer=self._checkpointer)
            for name, builder in workflows.items()
        }

    async def start(
        self, workflow: str, record_id: UUID, state: AgentState, job_id: UUID
    ) -> RunStatus:
        """Run a workflow, or continue it when an earlier attempt was cut short."""
        thread_id = f"{workflow}:{record_id}"
        graph = self._graph_for(thread_id)
        async with self._only_run_of(thread_id):
            saved = await graph.aget_state(self._config(thread_id))
            if not saved.values and not saved.next:
                return await self._run(graph, state, thread_id, job_id)
            if saved.interrupts:
                return RunStatus.WAITING
            if saved.next:
                return await self._run(graph, None, thread_id, job_id)
            return RunStatus.FINISHED

    async def resume(
        self, thread_id: str, approval_id: str, decision: str, job_id: UUID
    ) -> RunStatus:
        """Continue a workflow that waits for this approval. Safe to repeat."""
        graph = self._graph_for(thread_id)
        async with self._only_run_of(thread_id):
            saved = await graph.aget_state(self._config(thread_id))
            if saved.next and not saved.interrupts:
                # Cut short before it began waiting, or after an earlier resume
                await self._run(graph, None, thread_id, job_id)
                saved = await graph.aget_state(self._config(thread_id))
            if not saved.next:
                return RunStatus.FINISHED
            for waiting in saved.interrupts:
                if waiting.value["approval_id"] == approval_id:
                    command: Command[Any] = Command(resume={waiting.id: decision})
                    return await self._run(graph, command, thread_id, job_id)
            logger.info("resume_ignored", approval_id=approval_id)
            return RunStatus.WAITING

    async def forget(self, thread_id: str) -> None:
        """Delete the saved state of a finished run."""
        await self._checkpointer.adelete_thread(thread_id)

    async def _run(
        self,
        graph: Compiled,
        run_input: AgentState | Command[Any] | None,
        thread_id: str,
        job_id: UUID,
    ) -> RunStatus:
        output = await graph.ainvoke(
            run_input,
            self._config(thread_id),
            context=RunContext(job_id=job_id, thread_id=thread_id),
            # Save each step before starting the next, so a crash repeats at most one
            durability="sync",
            version="v2",
        )
        return RunStatus.WAITING if output.interrupts else RunStatus.FINISHED

    def _graph_for(self, thread_id: str) -> Compiled:
        name = thread_id.partition(":")[0]
        if name not in self._workflows:
            raise UnknownWorkflowError(name)
        return self._workflows[name]

    @staticmethod
    def _config(thread_id: str) -> RunnableConfig:
        return {"configurable": {"thread_id": thread_id}}

    @asynccontextmanager
    async def _only_run_of(self, thread_id: str) -> AsyncIterator[None]:
        """Hold a database lock, so two workers never advance the same run."""
        async with self._pool.connection() as connection:
            cursor = await connection.execute(
                "SELECT pg_try_advisory_lock(hashtextextended(%s, 0)) AS locked", (thread_id,)
            )
            row = await cursor.fetchone()
            if row is None or not row["locked"]:
                raise ThreadBusyError(delay_seconds=5)
            try:
                yield
            finally:
                await connection.execute(
                    "SELECT pg_advisory_unlock(hashtextextended(%s, 0))", (thread_id,)
                )
