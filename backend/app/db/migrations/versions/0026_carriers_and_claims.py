"""events.uxs_carriers, uxs_labels.judged_carriers and claims: diffusion-carrier evidence and
claims about how drone capability spreads (ADR 0016 F8 and §4, adopted for the dashboard on
2026-11-29; PLAN.md decision 20)

The carrier arrays start empty, so every existing UxS label stays current.

Revision ID: 0026
Revises: 0025
Create Date: 2026-11-29 22:00:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY

# Values as of this revision (inlined so later model edits never rewrite history).
CARRIERS = (
    "procurement_or_components", "foreign_training", "veteran_or_ex_military",
    "alliance_transfer", "online_footage_or_tutorial", "sale_regulation",
)  # fmt: skip
MISSIONS = (
    "surveillance", "route_security", "overwatch", "attack", "logistics",
    "coercion_or_propaganda", "surveillance_of_security_forces", "monitoring_economic_activity",
)  # fmt: skip
PAYLOADS = (
    "explosive_or_grenade", "ied", "camera_or_thermal", "release_mechanism", "supply",
    "loudspeaker_or_light", "none_reported",
)  # fmt: skip
CAPABILITIES = ("coordinated_multi_uxs", "relay_or_repeater", "autonomy")
OLD_LABEL_ITEMS = ("activity", "platform", *MISSIONS, *PAYLOADS, *CAPABILITIES)
NEW_LABEL_ITEMS = (*OLD_LABEL_ITEMS, *CARRIERS)
MECHANISMS = (
    "commercial_procurement", "foreign_training", "veteran_or_ex_military", "alliance_transfer",
    "online_diffusion", "independent_development",
)  # fmt: skip
TYPES = ("allegation", "official_statement", "seizure_based_inference", "expert_assessment")
SPECIFICITY = ("specific", "general")
STATUSES = ("reported", "disputed")

revision: str = "0026"
down_revision: Union[str, Sequence[str], None] = "0025"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _q(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in values)


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({_q(values)})"


def _array(table: str, column: str) -> None:
    op.add_column(
        table, sa.Column(column, ARRAY(sa.String(40)), server_default="{}", nullable=False)
    )
    op.create_check_constraint(
        op.f(f"ck_{table}_{column}"), table, f"{column} <@ ARRAY[{_q(CARRIERS)}]::varchar[]"
    )


def _wrong(items: tuple[str, ...]) -> None:
    name = op.f("ck_uxs_labels_wrong")
    op.drop_constraint(name, "uxs_labels", type_="check")
    op.create_check_constraint(name, "uxs_labels", f"wrong <@ ARRAY[{_q(items)}]::varchar[]")


def _now(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def upgrade() -> None:
    _array("events", "uxs_carriers")
    _array("uxs_labels", "judged_carriers")
    _wrong(NEW_LABEL_ITEMS)
    op.create_table(
        "claims",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("source_key", sa.String(64), nullable=False),
        sa.Column("document_id", sa.Integer(), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("reported_on", sa.Date(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("mechanism", sa.String(32), nullable=False),
        sa.Column("claim_type", sa.String(32), nullable=False),
        sa.Column("claimant", sa.String(160), nullable=False),
        sa.Column("cited_origin", sa.String(200), nullable=True),
        sa.Column("specificity", sa.String(16), nullable=False),
        sa.Column("actor_id", sa.Integer(), nullable=True),
        sa.Column("evidence", sa.String(300), nullable=True),
        sa.Column("reliability", sa.String(1), nullable=False),
        sa.Column("credibility", sa.SmallInteger(), nullable=False),
        sa.Column("status", sa.String(16), server_default="reported", nullable=False),
        sa.Column("dispute_note", sa.Text(), nullable=True),
        sa.Column("llm_model", sa.String(64), nullable=True),
        sa.Column("prompt_version", sa.String(32), nullable=True),
        sa.Column("llm_input_tokens", sa.BigInteger(), nullable=True),
        sa.Column("llm_output_tokens", sa.BigInteger(), nullable=True),
        _now("created_at"),
        _now("updated_at"),
        sa.CheckConstraint(_in("mechanism", MECHANISMS), name=op.f("ck_claims_mechanism")),
        sa.CheckConstraint(_in("claim_type", TYPES), name=op.f("ck_claims_claim_type")),
        sa.CheckConstraint(_in("specificity", SPECIFICITY), name=op.f("ck_claims_specificity")),
        sa.CheckConstraint(_in("status", STATUSES), name=op.f("ck_claims_status")),
        sa.CheckConstraint(
            _in("reliability", ("A", "B", "C", "D", "E", "F")), name=op.f("ck_claims_reliability")
        ),
        sa.CheckConstraint("credibility BETWEEN 1 AND 6", name=op.f("ck_claims_credibility")),
        sa.ForeignKeyConstraint(
            ["document_id"], ["documents.id"], name=op.f("fk_claims_document_id_documents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"], ["sources.id"], name=op.f("fk_claims_source_id_sources")
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"], ["actors.id"], name=op.f("fk_claims_actor_id_actors"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_claims")),
        sa.UniqueConstraint("source_key", name=op.f("uq_claims_source_key")),
    )  # fmt: skip
    op.create_index(op.f("ix_claims_document_id"), "claims", ["document_id"])
    op.create_index(op.f("ix_claims_mechanism"), "claims", ["mechanism"])


def downgrade() -> None:
    op.drop_table("claims")
    _wrong(OLD_LABEL_ITEMS)
    op.drop_column("uxs_labels", "judged_carriers")
    op.drop_column("events", "uxs_carriers")
