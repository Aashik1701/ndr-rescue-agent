"""Operator attribution, recovery evidence, retention markers and a key check."""

import sqlalchemy as sa
from alembic import op

revision = "0006_operations"
down_revision = "0005_pilot_channel"


def upgrade():
    op.add_column("conversations", sa.Column("owner", sa.String()))
    op.add_column(
        "conversations", sa.Column("purged", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "conversations",
        sa.Column(
            "ref",
            sa.Uuid(),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
    )
    op.create_unique_constraint("uq_ref", "conversations", ["ref"])
    op.add_column("conversation_events", sa.Column("actor", sa.String()))
    for name in ("sent_at", "checked_at", "reviewed_at"):
        op.add_column("tms_outbox", sa.Column(name, sa.DateTime(timezone=True)))
    for name in ("finding", "reviewed_by"):
        op.add_column("tms_outbox", sa.Column(name, sa.String()))
    # Older rows did not record dispatch. Any attempt may have reached the TMS.
    op.execute("UPDATE tms_outbox SET sent_at = created WHERE attempts > 0")
    op.create_table(
        "key_check",
        sa.Column("name", sa.String(), primary_key=True),
        sa.Column("fingerprint", sa.String(), nullable=False),
    )


def downgrade():
    op.drop_table("key_check")
    for name in ("sent_at", "checked_at", "reviewed_at", "finding", "reviewed_by"):
        op.drop_column("tms_outbox", name)
    op.drop_column("conversation_events", "actor")
    op.drop_constraint("uq_ref", "conversations", type_="unique")
    for name in ("owner", "purged", "ref"):
        op.drop_column("conversations", name)
