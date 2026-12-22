"""Persist encrypted shipment operations before delivery."""

import sqlalchemy as sa
from alembic import op

revision = "0001_outbox"
down_revision = None


def upgrade():
    op.create_table(
        "tms_outbox",
        sa.Column("identity", sa.String(), primary_key=True),
        *(
            sa.Column(name, sa.String(), nullable=False)
            for name in ("tenant", "awb", "ndr", "action")
        ),
        sa.Column("sealed", sa.LargeBinary(), nullable=False),
        sa.Column("status", sa.String(), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error", sa.String()),
        *(
            sa.Column(
                name,
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            )
            for name in ("created", "due")
        ),
    )
    op.create_index(
        "uq_reattempt",
        "tms_outbox",
        ["tenant", "awb", "ndr"],
        unique=True,
        postgresql_where=sa.text("action = 'reattempt'"),
    )
    op.create_index(
        "ix_pending",
        "tms_outbox",
        ["due"],
        postgresql_where=sa.text("status = 'pending'"),
    )


def downgrade():
    op.drop_table("tms_outbox")
