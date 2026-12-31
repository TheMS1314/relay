"""Index per-destination delivery counts and scheduled work."""

from alembic import op

revision = "e31e76c04f9a"
down_revision = "0369ca124156"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_delivery_destination_status", "deliveries", ["destination_id", "status"])
    op.create_index("ix_outbox_delivery_status", "outbox_messages", ["delivery_id", "status"])


def downgrade() -> None:
    op.drop_index("ix_outbox_delivery_status", table_name="outbox_messages")
    op.drop_index("ix_delivery_destination_status", table_name="deliveries")
