"""coding_samples: registry of hand-coding draws (ADR 0016)

Every pilot, validation or re-code sample is registered with its seed and records, so a later
draw can exclude earlier ones. The sheets stay in data/raw/coding/ (never committed).

Revision ID: 0025
Revises: 0024
Create Date: 2026-11-29 02:00:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

PURPOSES = ("pilot", "validation", "recode")  # as of this revision

revision: str = "0025"
down_revision: Union[str, Sequence[str], None] = "0024"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "coding_samples",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("purpose", sa.String(16), nullable=False),
        sa.Column("scheme_version", sa.String(64), nullable=False),
        sa.Column("seed", sa.BigInteger(), nullable=False),
        sa.Column("event_ids", ARRAY(sa.Integer()), nullable=False),
        sa.Column("strata", JSONB(), nullable=False),
        sa.Column("output_dir", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            f"purpose IN ({', '.join(repr(p) for p in PURPOSES)})",
            name=op.f("ck_coding_samples_purpose"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_coding_samples")),
        sa.UniqueConstraint("name", name=op.f("uq_coding_samples_name")),
        sa.UniqueConstraint("seed", name=op.f("uq_coding_samples_seed")),
    )


def downgrade() -> None:
    op.drop_table("coding_samples")
