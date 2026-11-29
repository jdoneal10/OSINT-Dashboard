"""search_leads: topic-search hits on sites with no registered feed (ADR 0010 amendment 5)

Only search metadata is stored (URL, title, snippet); the page is fetched only after the
owner registers the site as a feed, which records its terms and adds it to the outbound
allowlist (ADR 0008 §2).

Revision ID: 0023
Revises: 0022
Create Date: 2026-11-28 12:00:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# Values as of this revision (inlined so later model edits never rewrite history).
PROVIDERS = ("gdelt", "marginalia")
STATUSES = ("new", "fetched", "dismissed")

revision: str = "0023"
down_revision: Union[str, Sequence[str], None] = "0022"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def upgrade() -> None:
    op.create_table(
        "search_leads",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("url_key", sa.String(512), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("domain", sa.String(255), nullable=False),
        sa.Column("provider", sa.String(16), nullable=False),
        sa.Column("topic", sa.String(32), nullable=False),
        sa.Column("query", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("snippet", sa.Text(), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "first_seen_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "last_seen_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("document_id", sa.Integer(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(_in("provider", PROVIDERS), name=op.f("ck_search_leads_provider")),
        sa.CheckConstraint(_in("status", STATUSES), name=op.f("ck_search_leads_status")),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_search_leads_document_id_documents"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_search_leads")),
        sa.UniqueConstraint("url_key", name=op.f("uq_search_leads_url_key")),
    )
    op.create_index(op.f("ix_search_leads_domain"), "search_leads", ["domain"])
    op.create_index(op.f("ix_search_leads_status"), "search_leads", ["status"])


def downgrade() -> None:
    op.drop_index(op.f("ix_search_leads_status"), table_name="search_leads")
    op.drop_index(op.f("ix_search_leads_domain"), table_name="search_leads")
    op.drop_table("search_leads")
