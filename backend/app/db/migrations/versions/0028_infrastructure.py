"""infrastructure: mapped infrastructure points for the map layer and correlation (ADR 0018)

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-04 21:00:00
"""

from typing import Sequence, Union

import geoalchemy2
import sqlalchemy as sa
from alembic import op

revision: str = "0028"
down_revision: Union[str, None] = "0027"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "infrastructure",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(512)),
        sa.Column("alt_name", sa.String(512)),
        sa.Column("feature", sa.String(128), nullable=False),
        sa.Column("subtype", sa.String(128), nullable=False),
        sa.Column("category", sa.String(64), nullable=False),
        sa.Column("major", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column(
            "geom",
            geoalchemy2.Geography(geometry_type="POINT", srid=4326, spatial_index=False),
            nullable=False,
        ),
        sa.Column("origin", sa.String(64), nullable=False),
        sa.Column("origin_updated", sa.Date()),
        sa.Column("source_id", sa.Integer(), sa.ForeignKey("sources.id"), nullable=False),
        sa.Column("source_key", sa.String(512), nullable=False),
        sa.Column("source_url", sa.Text()),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("confidence", sa.Numeric(4, 3)),
        sa.Column("credibility", sa.Integer()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "confidence IS NULL OR (confidence >= 0 AND confidence <= 1)",
            name=op.f("ck_infrastructure_conf"),
        ),
        sa.CheckConstraint(
            "credibility IS NULL OR credibility BETWEEN 1 AND 6", name=op.f("ck_infrastructure_cred")
        ),
        sa.UniqueConstraint("source_id", "source_key", name=op.f("uq_infrastructure_source_key")),
    )
    op.create_index(op.f("ix_infrastructure_source_id"), "infrastructure", ["source_id"])
    op.create_index(
        op.f("ix_infrastructure_geom_gist"), "infrastructure", ["geom"], postgresql_using="gist"
    )
    op.create_index(
        op.f("ix_infrastructure_category_major"), "infrastructure", ["category", "major"]
    )


def downgrade() -> None:
    op.drop_table("infrastructure")
