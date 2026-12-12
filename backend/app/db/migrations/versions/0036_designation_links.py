"""designation links: the parties OFAC says a listing is linked to (ADR 0021)

Revision ID: 0036
Revises: 0035
Create Date: 2026-12-11 22:30:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0036"
down_revision: Union[str, None] = "0035"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "designations",
        sa.Column(
            "linked_to", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False
        ),
    )
    op.add_column(
        "designation_actors",
        sa.Column("basis", sa.String(16), server_default="named", nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_designation_actors_basis"),
        "designation_actors",
        "basis IN ('named', 'linked', 'linked_via')",
    )


def downgrade() -> None:
    # Rows that exist only because of a link would read as the group's own designation.
    op.execute("DELETE FROM designation_actors WHERE basis <> 'named'")
    op.drop_constraint(op.f("ck_designation_actors_basis"), "designation_actors", type_="check")
    op.drop_column("designation_actors", "basis")
    op.drop_column("designations", "linked_to")
