"""Conversation state, private message history and tenant-scoped suppression."""

import sqlalchemy as sa
from alembic import op

revision = "0002_conversations"
down_revision = "0001_outbox"


def upgrade():
    op.create_table(
        "conversations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        *(
            sa.Column(k, sa.String(), nullable=False)
            for k in ("tenant", "contact", "awb", "ndr")
        ),
        sa.Column("sealed", sa.LargeBinary(), nullable=False),
        sa.UniqueConstraint("tenant", "ndr", name="uq_tenant_ndr"),
    )
    op.create_table("suppressions", sa.Column("contact", sa.String(), primary_key=True))
    op.create_table(
        "conversation_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "conversation",
            sa.Uuid(),
            sa.ForeignKey("conversations.id"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "created",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("sealed", sa.LargeBinary(), nullable=False),
    )


def downgrade():
    op.drop_table("conversation_events")
    op.drop_table("suppressions")
    op.drop_table("conversations")
