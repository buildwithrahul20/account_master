"""Merge divergent 0026 heads (fix_ae_username and material_vouchers).

Both migrations branch off 0025_seed_full_coa independently. This merge
revision reconciles them into a single head with no schema changes of
its own.

Revision ID: 0027_merge_heads
Revises: 0026_fix_ae_username, 0026_material_vouchers
Create Date: 2026-06-20
"""
from typing import Sequence, Union

revision: str = "0027_merge_heads"
down_revision: Union[str, Sequence[str], None] = (
    "0026_fix_ae_username",
    "0026_material_vouchers",
)
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
