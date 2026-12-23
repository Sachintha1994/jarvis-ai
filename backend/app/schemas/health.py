from typing import Literal

from pydantic import BaseModel

State = Literal["ok", "unavailable"]


class HealthResponse(BaseModel):
    status: State
    database: State


class LivenessResponse(BaseModel):
    status: Literal["ok"] = "ok"
