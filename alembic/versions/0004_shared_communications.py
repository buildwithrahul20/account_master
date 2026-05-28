"""Create shared.communications — log of every outbound message (email/SMS/etc).

Owned by accountMaster because it lives in the `shared` schema and any app on
the platform may write to it (procurement vendor invites, accountMaster voucher
notifications, etc.). Procurement re-declares the SQLAlchemy model for ORM use
only and never alters this table.

Schema rationale:
  - `channel` future-proofs for SMS/push without restructuring (email-only today)
  - `related_entity_type` + `related_entity_id` lets you trace *why* a message
    was sent (e.g., vendor says "I didn't get the invite" → query by vendor_code)
  - `status` + `error_message` enables a future retry job (cron picks failed rows)
  - No `delivered_at` — we can only confirm we handed it to the SMTP relay;
    actual inbox delivery needs webhook integration with the relay (out of scope)

Revision ID: 0004_shared_communications
Revises: 0003_rbac_roles_user_roles
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID


revision: str = "0004_shared_communications"
down_revision: Union[str, None] = "0003_rbac_roles_user_roles"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "communications",
        sa.Column("id", UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("channel", sa.String(20), nullable=False),               # "email" (today), "sms" / "push" / "in_app" later
        sa.Column("to_address", sa.String(255), nullable=False),           # email / phone / user_id
        sa.Column("from_address", sa.String(255), nullable=True),
        sa.Column("subject", sa.String(500), nullable=True),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False),                # "sent" | "failed"
        sa.Column("error_message", sa.Text(), nullable=True),              # populated when status='failed'
        sa.Column("related_entity_type", sa.String(50), nullable=True),    # e.g., "vendor_invite"
        sa.Column("related_entity_id", sa.String(50), nullable=True),      # e.g., "VEN0000002"
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        schema="shared",
    )
    op.create_index(
        "ix_communications_related",
        "communications",
        ["related_entity_type", "related_entity_id"],
        schema="shared",
    )
    op.create_index(
        "ix_communications_status_created",
        "communications",
        ["status", "created_at"],
        schema="shared",
    )


def downgrade() -> None:
    op.drop_index("ix_communications_status_created", table_name="communications", schema="shared")
    op.drop_index("ix_communications_related", table_name="communications", schema="shared")
    op.drop_table("communications", schema="shared")
