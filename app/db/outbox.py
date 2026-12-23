from datetime import datetime

from sqlalchemy import DateTime, Index, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class OutboxRow(Base):
    __tablename__ = "tms_outbox"
    __table_args__ = (
        Index(
            "uq_reattempt",
            "tenant",
            "awb",
            "ndr",
            unique=True,
            postgresql_where=text("action = 'reattempt'"),
        ),
        Index("ix_pending", "due", postgresql_where=text("status = 'pending'")),
    )
    identity: Mapped[str] = mapped_column(primary_key=True)
    tenant: Mapped[str]
    awb: Mapped[str]
    ndr: Mapped[str]
    action: Mapped[str]
    sealed: Mapped[bytes]
    status: Mapped[str] = mapped_column(server_default="pending")
    attempts: Mapped[int] = mapped_column(server_default="0")
    error: Mapped[str | None]
    # Set just before each write leaves. Without it, the TMS never saw the request.
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finding: Mapped[str | None]
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_by: Mapped[str | None]
    created: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    due: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
