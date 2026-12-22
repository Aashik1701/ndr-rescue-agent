from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (UniqueConstraint("tenant", "ndr", name="uq_tenant_ndr"),)
    id: Mapped[UUID] = mapped_column(primary_key=True)
    tenant: Mapped[str]
    contact: Mapped[str]
    awb: Mapped[str]
    ndr: Mapped[str]
    sealed: Mapped[bytes]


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
    role: Mapped[str]
    sealed: Mapped[bytes]
