"""seizure methods: conveyance and concealment as sources report them (extract-v16, rule S7)

Revision ID: 0030
Revises: 0029
Create Date: 2026-12-07 23:00:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0030"
down_revision: Union[str, None] = "0029"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CONVEYANCES = (
    "tunnel", "semi_submersible", "go_fast_boat", "other_vessel", "shipping_container",
    "cargo_truck", "passenger_vehicle", "bus", "rail", "light_aircraft", "drone",
    "parcel_or_courier", "on_foot", "other",
)  # fmt: skip
CONCEALMENTS = (
    "hidden_compartment", "among_legitimate_cargo", "disguised_as_other_goods", "on_body",
    "not_hidden",
)  # fmt: skip


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN (" + ", ".join(f"'{v}'" for v in values) + ")"


def upgrade() -> None:
    op.add_column("seizures", sa.Column("conveyance", sa.String(24)))
    op.add_column("seizures", sa.Column("concealment", sa.String(32)))
    op.execute(
        f"ALTER TABLE seizures ADD CONSTRAINT ck_seizures_conveyance "
        f"CHECK ({_in('conveyance', CONVEYANCES)})"
    )
    op.execute(
        f"ALTER TABLE seizures ADD CONSTRAINT ck_seizures_concealment "
        f"CHECK ({_in('concealment', CONCEALMENTS)})"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE seizures DROP CONSTRAINT ck_seizures_concealment")
    op.execute("ALTER TABLE seizures DROP CONSTRAINT ck_seizures_conveyance")
    op.drop_column("seizures", "concealment")
    op.drop_column("seizures", "conveyance")
