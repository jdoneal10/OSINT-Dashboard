"""seizures: commercial air conveyances and a cash currency (extract-v17)

Revision ID: 0032
Revises: 0031
Create Date: 2026-12-09 20:30:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0032"
down_revision: Union[str, None] = "0031"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OLD = (
    "tunnel", "semi_submersible", "go_fast_boat", "other_vessel", "shipping_container",
    "cargo_truck", "passenger_vehicle", "bus", "rail", "light_aircraft", "drone",
    "parcel_or_courier", "on_foot", "other",
)  # fmt: skip
NEW = (*OLD[:10], "air_cargo", "air_passenger", *OLD[10:])


def _in(values: tuple[str, ...]) -> str:
    return "conveyance IN (" + ", ".join(f"'{v}'" for v in values) + ")"


def upgrade() -> None:
    op.execute("ALTER TABLE seizures DROP CONSTRAINT ck_seizures_conveyance")
    op.execute(f"ALTER TABLE seizures ADD CONSTRAINT ck_seizures_conveyance CHECK ({_in(NEW)})")
    op.add_column("seizures", sa.Column("currency", sa.String(3)))
    op.execute(
        "ALTER TABLE seizures ADD CONSTRAINT ck_seizures_currency "
        "CHECK (currency IS NULL OR currency ~ '^[A-Z]{3}$')"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE seizures DROP CONSTRAINT ck_seizures_currency")
    op.drop_column("seizures", "currency")
    op.execute(
        "UPDATE seizures SET conveyance = 'other' "
        "WHERE conveyance IN ('air_cargo', 'air_passenger')"
    )
    op.execute("ALTER TABLE seizures DROP CONSTRAINT ck_seizures_conveyance")
    op.execute(f"ALTER TABLE seizures ADD CONSTRAINT ck_seizures_conveyance CHECK ({_in(OLD)})")
