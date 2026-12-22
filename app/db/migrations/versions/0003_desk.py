"""Indexed inbox and durable reminder deadlines. Existing sessions are hydrated at startup."""

import sqlalchemy as sa
from alembic import op

revision = "0003_desk"
down_revision = "0002_conversations"
labels = ("brand", "reason", "language", "status", "outcome", "operation")
dates = ("received", "updated", "due", "contacted", "resolved", "handoff", "delivered")


def upgrade():
    for name in labels:
        op.add_column("conversations", sa.Column(name, sa.String()))
    for name in dates:
        op.add_column("conversations", sa.Column(name, sa.DateTime(timezone=True)))
    op.add_column(
        "conversations",
        sa.Column("model_cost", sa.Numeric(), nullable=False, server_default="0"),
    )
    op.create_index("ix_inbox", "conversations", ["tenant", "updated"])
    op.create_index("ix_reminders", "conversations", ["due"])
    op.create_index("ix_operation", "conversations", ["operation"])


def downgrade():
    for name in ("ix_inbox", "ix_reminders", "ix_operation"):
        op.drop_index(name, table_name="conversations")
    for name in (*labels, *dates, "model_cost"):
        op.drop_column("conversations", name)
