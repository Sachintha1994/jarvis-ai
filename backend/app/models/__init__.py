"""Every model is imported here so that Alembic can see it."""

from app.models.alert import Alert, AlertKind
from app.models.approval import Approval, ApprovalStatus
from app.models.assistant import ChatMessage, ChatRole, ChatSession, Memory
from app.models.audit_log import AuditLog
from app.models.base import Base
from app.models.briefing import Briefing
from app.models.connected_account import (
    AccountStatus,
    ConnectedAccount,
    OAuthToken,
    Provider,
    TokenPurpose,
)
from app.models.contact import Contact, EmailAddress, Importance, ImportanceSource
from app.models.email import (
    SAMPLE_MODEL,
    Direction,
    Email,
    EmailSummary,
    Priority,
    ProcessingStatus,
)
from app.models.job import Job, JobStatus
from app.models.notification import DeliveryStatus, NotificationLog
from app.models.processing_log import ProcessingLog
from app.models.reply_draft import DraftStatus, ReplyDraft
from app.models.task import OPEN_TASKS, Task, TaskPriority, TaskSource, TaskStatus
from app.models.user import User
from app.models.user_session import SignIn, UserSession

__all__ = [
    "OPEN_TASKS",
    "SAMPLE_MODEL",
    "AccountStatus",
    "Alert",
    "AlertKind",
    "Approval",
    "ApprovalStatus",
    "AuditLog",
    "Base",
    "Briefing",
    "ChatMessage",
    "ChatRole",
    "ChatSession",
    "ConnectedAccount",
    "Contact",
    "DeliveryStatus",
    "Direction",
    "DraftStatus",
    "Email",
    "EmailAddress",
    "EmailSummary",
    "Importance",
    "ImportanceSource",
    "Job",
    "JobStatus",
    "Memory",
    "NotificationLog",
    "OAuthToken",
    "Priority",
    "ProcessingLog",
    "ProcessingStatus",
    "Provider",
    "ReplyDraft",
    "SignIn",
    "Task",
    "TaskPriority",
    "TaskSource",
    "TaskStatus",
    "TokenPurpose",
    "User",
    "UserSession",
]
