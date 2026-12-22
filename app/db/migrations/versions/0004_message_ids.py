"""Deduplicate chat and desk submissions across disconnects."""

import sqlalchemy as sa
from alembic import op

revision = "0004_message_ids"
down_revision = "0003_desk"


def upgrade():
    op.add_column("conversation_events", sa.Column("submission", sa.Uuid()))
    op.create_unique_constraint(
        "uq_submission", "conversation_events", ["conversation", "role", "submission"]
    )


def downgrade():
    op.drop_constraint("uq_submission", "conversation_events", type_="unique")
    op.drop_column("conversation_events", "submission")
