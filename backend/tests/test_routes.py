"""Route indicators (decision 21): shares, change points, displacement. Synthetic data."""

from __future__ import annotations

import datetime as dt
import random

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analytics import routes
from app.db.models import BorderMetric, Event, Node, Source

NOW = dt.datetime(2026, 12, 7, tzinfo=dt.UTC)


def _months(n: int, start: dt.date = dt.date(2023, 1, 1)) -> list[dt.date]:
    out, m = [], start
    for _ in range(n):
        out.append(m)
        m = (m.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    return out


def test_segments_find_a_step_and_ignore_noise() -> None:
    rng = random.Random(7)  # noqa: S311 - reproducible test noise
    step = [0.2 + rng.gauss(0, 0.01) for _ in range(18)]
    step += [0.5 + rng.gauss(0, 0.01) for _ in range(18)]
    assert routes.segments(step) == [0, 18]
    flat = [0.3 + rng.gauss(0, 0.02) for _ in range(36)]
    assert routes.segments(flat) == [0]
    assert routes.segments([0.1] * 8) == [0]  # too short for two segments


def test_shares_fill_gaps_and_mark_empty_months() -> None:
    a, b, c = dt.date(2024, 1, 1), dt.date(2024, 2, 1), dt.date(2024, 3, 1)
    months, totals, shares = routes.to_shares({"x": {a: 3.0, c: 1.0}, "y": {a: 1.0}})
    assert months == [a, b, c]
    assert totals == [4.0, 0.0, 1.0]
    assert shares["x"] == [0.75, None, 1.0]


def test_displacement_names_the_nodes_that_rose() -> None:
    months = _months(24)
    shares: dict[str, list[float | None]] = {
        "falls": [0.6] * 12 + [0.3] * 12,
        "rises": [0.2] * 12 + [0.5] * 12,
        "flat": [0.2] * 24,
    }
    change = routes.changes_for("falls", months, shares["falls"])[0]
    assert change.month == months[12]
    assert round(change.delta, 2) == -0.3
    d = routes.displacement(change, months, shares)
    assert [n for n, _ in d.gains] == ["rises"]


def test_a_month_with_no_data_is_not_a_drop_in_share() -> None:
    months = _months(25)
    steady: list[float | None] = [0.6] * 25
    for gap in (6, 7, 8, 9, 10, 11):  # half a year missing from the snapshot
        steady[gap] = None
    assert routes.changes_for("steady", months, steady) == []


def _cbp(session: Session, slug: str, month: dt.date, value: float, metric: str) -> None:
    node = session.scalars(select(Node).where(Node.slug == slug)).one()
    sid = session.scalars(select(Source.id).where(Source.slug == "cbp")).one()
    dims = {"component": "Office of Field Operations", "drug_type": "Fentanyl",
            "land_filter": "Land Only"}  # fmt: skip
    session.add(BorderMetric(
        source_id=sid, retrieved_at=NOW, snapshot_date=dt.date(2026, 11, 5), metric=metric,
        aor_node_id=node.id, aor_label=node.name, fiscal_year=month.year, month=month,
        dimensions=dims, dimension_key="Fentanyl|Land Only", value=value,
    ))  # fmt: skip


def test_endpoint_reports_a_shift_between_field_offices(
    seeded: Session, client: TestClient
) -> None:
    for i, m in enumerate(_months(24)):
        sd, tu = (60.0, 40.0) if i < 12 else (30.0, 70.0)
        for metric in ("seizure_events", "seizure_lbs"):
            _cbp(seeded, "ofo-san-diego", m, sd, metric)
            _cbp(seeded, "ofo-tucson", m, tu, metric)
    seeded.commit()
    out = client.get(
        "/routes/indicators", params={"family": "cbp-seizures-ports", "group": "Fentanyl"}
    ).json()
    assert len(out["months"]) == 24
    changes = {(c["node"], c["month"]) for c in out["changes"]}
    assert ("ofo-san-diego", "2024-01-01") in changes
    fall = next(d for d in out["displacements"] if d["node"] == "ofo-san-diego")
    assert fall["gains"][0][0] == "ofo-tucson"
    assert out["nodes"][0]["weight_shares"] is not None
    assert any("not endorsed by CBP" in n for n in out["notices"])
    bad = client.get("/routes/indicators", params={"family": "cbp-seizures-ports", "group": "x"})
    assert bad.status_code == 422


def test_attacks_count_only_armed_groups_against_state_forces(seeded: Session) -> None:
    acled = seeded.scalars(select(Source.id).where(Source.slug == "acled")).one()

    def ev(key: str, inter1: str, inter2: str) -> None:
        seeded.add(Event(
            source_id=acled, source_key=key, retrieved_at=NOW, event_date=dt.date(2025, 3, 4),
            event_type="Battles", country_iso3="MEX", admin1_code="MX-SIN", geo_precision=2,
            geom=func.ST_GeogFromText("SRID=4326;POINT(-107.4 24.8)"),
            attributes={"inter1": inter1, "inter2": inter2},
        ))  # fmt: skip

    ev("a1", "Political militia", "State forces")
    ev("a2", "Political militia", "Civilians")
    ev("a3", "State forces", "Political militia")
    seeded.commit()
    assert routes.attack_counts(seeded) == {"MX-SIN": {dt.date(2025, 3, 1): 1.0}}
