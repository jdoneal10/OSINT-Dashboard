"""watchlist: precursor chemicals and goods TCOs procure, with HS codes (PLAN.md decision 23)

The Phase 0 table ``chemical_watchlist`` (empty until now) becomes ``watchlist``: chemicals
plus drone components, crypto-mining hardware, firearms and ammunition, each tied to an IR.

Revision ID: 0029
Revises: 0028
Create Date: 2026-12-07 22:00:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0029"
down_revision: Union[str, None] = "0028"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OLD_ROLES = ("precursor", "pre_precursor", "essential")
ROLES = OLD_ROLES + ("drone_component", "mining_hardware", "firearm", "ammunition")


def _in(values: tuple[str, ...]) -> str:
    return "role IN (" + ", ".join(f"'{v}'" for v in values) + ")"


def upgrade() -> None:
    op.rename_table("chemical_watchlist", "watchlist")
    op.execute("ALTER TABLE watchlist RENAME CONSTRAINT pk_chemical_watchlist TO pk_watchlist")
    op.execute(
        "ALTER TABLE watchlist RENAME CONSTRAINT uq_chemical_watchlist_name TO uq_watchlist_name"
    )
    op.execute("ALTER INDEX ix_chemical_watchlist_hs_code RENAME TO ix_watchlist_hs_code")
    op.execute("ALTER SEQUENCE chemical_watchlist_id_seq RENAME TO watchlist_id_seq")
    op.execute(
        "ALTER TABLE seizures RENAME CONSTRAINT fk_seizures_chemical_id_chemical_watchlist "
        "TO fk_seizures_chemical_id_watchlist"
    )
    op.execute("ALTER TABLE watchlist DROP CONSTRAINT ck_chemical_watchlist_role")
    op.execute(f"ALTER TABLE watchlist ADD CONSTRAINT ck_watchlist_role CHECK ({_in(ROLES)})")
    op.add_column("watchlist", sa.Column("slug", sa.String(64)))
    # Rows from before this migration get a placeholder slug; `make seed` replaces the set.
    op.execute("UPDATE watchlist SET slug = 'legacy-' || id WHERE slug IS NULL")
    op.alter_column("watchlist", "slug", nullable=False)
    op.execute("ALTER TABLE watchlist ADD CONSTRAINT uq_watchlist_slug UNIQUE (slug)")
    op.add_column(
        "watchlist",
        sa.Column("hs_specific", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column("watchlist", sa.Column("notes", sa.Text()))


def downgrade() -> None:
    op.execute("DELETE FROM watchlist WHERE " + _in(ROLES[len(OLD_ROLES) :]))
    op.drop_column("watchlist", "notes")
    op.drop_column("watchlist", "hs_specific")
    op.execute("ALTER TABLE watchlist DROP CONSTRAINT uq_watchlist_slug")
    op.drop_column("watchlist", "slug")
    op.execute("ALTER TABLE watchlist DROP CONSTRAINT ck_watchlist_role")
    op.execute(
        f"ALTER TABLE watchlist ADD CONSTRAINT ck_chemical_watchlist_role CHECK ({_in(OLD_ROLES)})"
    )
    op.execute(
        "ALTER TABLE seizures RENAME CONSTRAINT fk_seizures_chemical_id_watchlist "
        "TO fk_seizures_chemical_id_chemical_watchlist"
    )
    op.execute("ALTER SEQUENCE watchlist_id_seq RENAME TO chemical_watchlist_id_seq")
    op.execute("ALTER INDEX ix_watchlist_hs_code RENAME TO ix_chemical_watchlist_hs_code")
    op.execute(
        "ALTER TABLE watchlist RENAME CONSTRAINT uq_watchlist_name TO uq_chemical_watchlist_name"
    )
    op.execute("ALTER TABLE watchlist RENAME CONSTRAINT pk_watchlist TO pk_chemical_watchlist")
    op.rename_table("watchlist", "chemical_watchlist")
