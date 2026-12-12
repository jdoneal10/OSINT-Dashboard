"""firearm traces: ATF trace counts for firearms recovered in Mexico (ADR 0019 part 4)

Revision ID: 0031
Revises: 0030
Create Date: 2026-12-09 19:00:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0031"
down_revision: Union[str, None] = "0030"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "firearm_traces",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("source_id", sa.Integer(), sa.ForeignKey("sources.id"), nullable=False),
        sa.Column("source_url", sa.Text()),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.Column("report_title", sa.String(200), nullable=False),
        sa.Column("recovery_country", sa.String(2), nullable=False),
        sa.Column("table_name", sa.String(8), nullable=False),
        sa.Column("category", sa.String(32), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("traces", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint(
            "source_id",
            "recovery_country",
            "table_name",
            "category",
            "year",
            "as_of",
            name=op.f("uq_firearm_traces_edition"),
        ),  # fmt: skip
        sa.CheckConstraint(
            "table_name IN ('source','type')", name=op.f("ck_firearm_traces_table_name")
        ),
        sa.CheckConstraint("traces >= 0", name=op.f("ck_firearm_traces_traces")),
    )


def downgrade() -> None:
    op.drop_table("firearm_traces")
