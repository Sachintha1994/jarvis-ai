"""Actions that may run only after approval."""

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import PermanentJobError


class UnknownActionError(PermanentJobError):
    code = "unknown_action"


@dataclass(frozen=True)
class Action[P: BaseModel]:
    """`run` works inside the transaction that marks the approval as used, so database
    changes happen exactly once. An action that calls another system needs its own
    protection against repeats."""

    name: str
    payload: type[P]
    run: Callable[[AsyncSession, uuid.UUID, P], Awaitable[None]]


class ActionRegistry:
    def __init__(self, *actions: Action[Any]) -> None:
        self._actions = {action.name: action for action in actions}

    def validate(self, action_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        cleaned: dict[str, Any] = (
            self._get(action_type).payload.model_validate(payload).model_dump(mode="json")
        )
        return cleaned

    async def run(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        action_type: str,
        payload: dict[str, Any],
    ) -> None:
        action = self._get(action_type)
        await action.run(session, user_id, action.payload.model_validate(payload))

    def _get(self, action_type: str) -> Action[Any]:
        try:
            return self._actions[action_type]
        except KeyError:
            raise UnknownActionError(action_type) from None
