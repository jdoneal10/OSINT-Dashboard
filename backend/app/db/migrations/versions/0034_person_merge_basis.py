"""person merges: who decided, on what criteria and with what confidence (ADR 0013 am. 3)

Automatic merges (``app.enrich.person_automerge``) record their confidence and criteria; the
owner's undo is told apart from the undo re-extraction makes when it relinks an identity.

Revision ID: 0034
Revises: 0033
Create Date: 2026-12-10 20:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0034"
down_revision: str | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RELINK_NOTE = "relinked after re-extraction"


def upgrade() -> None:
    op.add_column(
        "person_merges",
        sa.Column("decided_by", sa.String(8), server_default="owner", nullable=False),
    )
    op.add_column("person_merges", sa.Column("confidence", sa.String(8), nullable=True))
    op.add_column("person_merges", sa.Column("criteria", postgresql.JSONB(), nullable=True))
    op.add_column("person_merges", sa.Column("undone_by", sa.String(8), nullable=True))
    op.create_check_constraint(
        "decided_by", "person_merges", "decided_by IN ('owner', 'auto', 'relink')"
    )
    op.create_check_constraint(
        "confidence", "person_merges", "confidence IS NULL OR confidence IN ('high', 'moderate')"
    )
    op.create_check_constraint(
        "undone_by", "person_merges", "undone_by IS NULL OR undone_by IN ('owner', 'relink')"
    )
    op.execute(
        sa.text("UPDATE person_merges SET decided_by = 'relink' WHERE note = :n").bindparams(
            n=RELINK_NOTE
        )
    )
    # Before this revision only re-extraction relinked an identity: it undid a group's links
    # and recreated them in the same moment. Any other undo was the owner's.
    op.execute(
        sa.text(
            """
            UPDATE person_merges u SET undone_by = CASE WHEN EXISTS (
                SELECT 1 FROM person_merges r
                WHERE r.note = :n AND abs(extract(epoch FROM r.created_at - u.undone_at)) < 5
            ) THEN 'relink' ELSE 'owner' END
            WHERE u.undone_at IS NOT NULL
            """
        ).bindparams(n=RELINK_NOTE)
    )


def downgrade() -> None:
    for name in ("undone_by", "confidence", "decided_by"):
        op.drop_constraint(op.f(f"ck_person_merges_{name}"), "person_merges", type_="check")
    for column in ("undone_by", "criteria", "confidence", "decided_by"):
        op.drop_column("person_merges", column)
