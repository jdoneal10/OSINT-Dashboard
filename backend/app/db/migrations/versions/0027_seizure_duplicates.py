"""seizures.duplicate_of_id: the same seizure reported by several documents (2026-12-04)

A seizure reported by four outlets was stored as four records, which inflated totals. A
duplicate points at the group's first record; NULL marks the record that stands for the
seizure. Grouping is ``app.enrich.seizure_groups`` (ADR 0017).

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-04 20:00:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0027"
down_revision: Union[str, None] = "0026"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "seizures",
        sa.Column(
            "duplicate_of_id",
            sa.Integer(),
            sa.ForeignKey("seizures.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index("ix_seizures_duplicate_of_id", "seizures", ["duplicate_of_id"])


def downgrade() -> None:
    op.drop_index("ix_seizures_duplicate_of_id", table_name="seizures")
    op.drop_column("seizures", "duplicate_of_id")  # drops its foreign key with it
