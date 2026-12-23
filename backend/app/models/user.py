from datetime import time

from sqlalchemy import Boolean, CheckConstraint, Index, Integer, Text, Time, false, func, text, true
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, RecordMixin


class User(RecordMixin, Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("keep_mail_days >= 30", name="keep_mail_days"),)

    email: Mapped[str] = mapped_column(Text)
    password_hash: Mapped[str] = mapped_column(Text)
    display_name: Mapped[str] = mapped_column(Text)
    timezone: Mapped[str] = mapped_column(Text, server_default="Asia/Colombo")
    # In the owner's timezone
    briefing_time: Mapped[time] = mapped_column(Time, server_default=text("'07:00'"))
    briefing_enabled: Mapped[bool] = mapped_column(Boolean, server_default=true())
    # To the owner's own Gmail, and only after they allowed it at Google
    briefing_email: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # Without being asked, for new mail that needs a reply
    draft_replies: Mapped[bool] = mapped_column(Boolean, server_default=true())
    # Older mail is deleted from Jarvis. Empty keeps everything.
    keep_mail_days: Mapped[int | None] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())


Index("uq_users_email_lower", func.lower(User.email), unique=True)
