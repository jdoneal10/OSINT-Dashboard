"""strategic_sites: state-actor context layer from the owner's PiX export (ADR 0011)

Revision ID: 0035
Revises: 0034
Create Date: 2026-12-11 06:00:00
"""

from typing import Sequence, Union

import geoalchemy2
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0035"
down_revision: Union[str, None] = "0034"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "strategic_sites",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(512), nullable=False),
        sa.Column("alt_name", sa.String(512)),
        sa.Column("actor_name", sa.Text(), nullable=False),
        sa.Column("actor_nation", sa.String(32), nullable=False),
        sa.Column("actor_type", sa.String(64)),
        sa.Column("category", sa.String(64), nullable=False),
        sa.Column("subcategory", sa.String(64)),
        sa.Column("subcategory_2", sa.String(64)),
        sa.Column("drone_supply", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("status", sa.String(32)),
        sa.Column("country_iso3", sa.String(3), nullable=False),
        sa.Column("admin1_code", sa.String(16)),
        sa.Column("admin1_name", sa.String(128)),
        sa.Column("city", sa.String(128)),
        sa.Column("location_precision", sa.String(32)),
        sa.Column(
            "geom", geoalchemy2.Geography(geometry_type="POINT", srid=4326, spatial_index=False)
        ),
        sa.Column("description", sa.Text()),
        sa.Column("dates", postgresql.JSONB(), nullable=False),
        sa.Column("last_updated", sa.Date()),
        sa.Column("sources", postgresql.JSONB(), nullable=False),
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
            name=op.f("ck_strategic_sites_conf"),
        ),
        sa.CheckConstraint(
            "credibility IS NULL OR credibility BETWEEN 1 AND 6",
            name=op.f("ck_strategic_sites_cred"),
        ),
        sa.UniqueConstraint("source_id", "source_key", name=op.f("uq_strategic_sites_source_key")),
    )
    op.create_index(op.f("ix_strategic_sites_source_id"), "strategic_sites", ["source_id"])
    op.create_index(
        op.f("ix_strategic_sites_geom_gist"), "strategic_sites", ["geom"], postgresql_using="gist"
    )
    op.create_index(
        op.f("ix_strategic_sites_country_category"),
        "strategic_sites",
        ["country_iso3", "category"],
    )


def downgrade() -> None:
    op.drop_table("strategic_sites")
