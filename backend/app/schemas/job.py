import uuid

from pydantic import BaseModel, ConfigDict

from app.models import JobStatus


class JobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    status: JobStatus
    attempts: int
    last_error: str | None
