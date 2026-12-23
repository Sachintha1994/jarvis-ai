from pydantic import BaseModel


class ErrorResponse(BaseModel):
    type: str = "about:blank"
    title: str
    status: int
    code: str
    detail: str
    request_id: str | None
