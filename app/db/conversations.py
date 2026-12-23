from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Index, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (
        UniqueConstraint("tenant", "ndr", name="uq_tenant_ndr"),
        UniqueConstraint("ref", name="uq_ref"),
        Index("ix_inbox", "tenant", "updated"),
        Index("ix_reminders", "due"),
        Index("ix_operation", "operation"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    tenant: Mapped[str]
    contact: Mapped[str]
    awb: Mapped[str]
    ndr: Mapped[str]
    sealed: Mapped[bytes]

    brand: Mapped[str | None]
    reason: Mapped[str | None]
    language: Mapped[str | None]
    status: Mapped[str | None]
    outcome: Mapped[str | None]
    operation: Mapped[str | None]
    received: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    due: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    opening_id: Mapped[int | None]
    attempted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    chat_delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    replied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    contacted: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    handoff: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    model_cost: Mapped[Decimal] = mapped_column(server_default="0")
    owner: Mapped[str | None]
    purged: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The id opens the customer's chat. Read-only operators receive this instead.
    ref: Mapped[UUID] = mapped_column(server_default=text("gen_random_uuid()"))


class Suppression(Base):
    __tablename__ = "suppressions"
    contact: Mapped[str] = mapped_column(primary_key=True)


class Event(Base):
    __tablename__ = "conversation_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    conversation: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id"), index=True
    )
    created: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    __table_args__ = (
        UniqueConstraint("conversation", "role", "submission", name="uq_submission"),
    )
    submission: Mapped[UUID | None]
    role: Mapped[str]
    sealed: Mapped[bytes]
    actor: Mapped[str | None]


class KeyCheck(Base):
    __tablename__ = "key_check"
    name: Mapped[str] = mapped_column(primary_key=True)
    fingerprint: Mapped[str]
