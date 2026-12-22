"""Track the first private inbox message separately from shipment delivery."""

import sqlalchemy as sa
from alembic import op

revision = "0005_pilot_channel"
down_revision = "0004_message_ids"
dates = (
    "attempted_at",
    "dispatched_at",
    "chat_delivered_at",
    "opened_at",
    "replied_at",
)


def upgrade():
    op.add_column("conversations", sa.Column("opening_id", sa.Integer()))
    for name in dates:
        op.add_column("conversations", sa.Column(name, sa.DateTime(timezone=True)))


def downgrade():
    for name in (*dates, "opening_id"):
        op.drop_column("conversations", name)
