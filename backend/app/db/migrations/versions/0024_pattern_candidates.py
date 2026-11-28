"""pattern_candidates: emerging-pattern candidates for the owner's review (ADR 0015, IR 7)

Detector output only. A candidate becomes an indicator only when the owner writes it into
framework §4; nothing here is a finding.

Revision ID: 0024
Revises: 0023
Create Date: 2026-11-28 18:00:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

# Values as of this revision (inlined so later model edits never rewrite history).
TOPICS = ("uxs", "energy")
KINDS = ("first", "first_in_state", "share_shift", "emerging_term")
STATUSES = ("new", "watch", "dismissed", "promoted")

revision: str = "0024"
down_revision: Union[str, Sequence[str], None] = "0023"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _now(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def upgrade() -> None:
    op.create_table(
        "pattern_candidates",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("topic", sa.String(16), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("key", sa.String(200), nullable=False),
        sa.Column("scope", sa.String(128), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("evidence", JSONB(), nullable=False),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        _now("first_detected_at"),
        _now("last_detected_at"),
        _now("created_at"),
        _now("updated_at"),
        sa.CheckConstraint(_in("topic", TOPICS), name=op.f("ck_pattern_candidates_topic")),
        sa.CheckConstraint(_in("kind", KINDS), name=op.f("ck_pattern_candidates_kind")),
        sa.CheckConstraint(_in("status", STATUSES), name=op.f("ck_pattern_candidates_status")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pattern_candidates")),
        sa.UniqueConstraint("topic", "kind", "key", "scope", name="uq_pattern_candidates_identity"),
    )
    op.create_index(op.f("ix_pattern_candidates_active"), "pattern_candidates", ["active"])


def downgrade() -> None:
    op.drop_index(op.f("ix_pattern_candidates_active"), table_name="pattern_candidates")
    op.drop_table("pattern_candidates")
