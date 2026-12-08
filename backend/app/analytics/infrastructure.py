"""Events near mapped infrastructure, against a baseline (ADR 0018; local, no API calls).

Infrastructure clusters where people live, and so do events, so "near a pipeline" means little
on its own. For each topic (fuel theft, grid interactions, drone events...) this measures the
share of its events with a target within ``RADII_KM``, then the same share among a sample of all
ACLED events in the same period (the baseline). The ratio (lift) says whether the topic sits
near that infrastructure more than violence in general does.

Only events located to a town or better (``geo_precision`` 1) are used; for most that point is
the town's centre, so distances under a few kilometres mean nothing. Infrastructure is as mapped
in OpenStreetMap and NGA GeoNames, not verified. Results are cues for the owner's analysis.

    python -m app.analytics.infrastructure [--since 2024-01-01] [--baseline 4000]
"""

from __future__ import annotations

import argparse
import datetime as dt
import logging
from dataclasses import dataclass
from typing import Any

from sqlalchemy import ColumnElement, Text, and_, cast, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.models import Event, InfrastructureSite, Source
from app.db.session import session_factory

log = logging.getLogger(__name__)

RADII_KM = (5, 10)

# What to look for near each topic's events.
Site = InfrastructureSite
TARGETS: dict[str, ColumnElement[bool]] = {
    "oil and gas (pipelines, terminals, tanks, wells; not retail stations)": and_(
        Site.category == "Oil and Gas", Site.feature != "Fuel Station"
    ),
    "electrical substation": Site.subtype == "Power Station",
    "power plant": and_(
        Site.subtype == "Power Plant", Site.feature.not_in(("Solar Panel", "Wind Turbine"))
    ),
    "transmission tower or line": Site.subtype == "Power Transmission",
    "port": Site.subtype == "Port",
    "airport or airfield": Site.feature.in_(("Airport", "Airfield")),
    "prison": Site.feature == "Prison",
    "bridge": Site.subtype == "Bridge",
}

TOPICS: dict[str, ColumnElement[bool]] = {
    "fuel theft": Event.energy_indicators.contains(["fuel_theft"]),
    "grid interaction (ADR 0014)": Event.grid_interaction.is_not(None),
    "drone (UxS) events": Event.uxs_activity.is_not(None),
}


@dataclass
class Row:
    topic: str
    target: str
    km: int
    events: int
    near: int
    baseline_share: float

    @property
    def share(self) -> float:
        return self.near / self.events if self.events else 0.0

    @property
    def lift(self) -> float | None:
        return self.share / self.baseline_share if self.baseline_share else None


def _share_near(
    session: Session, event_ids: list[int], target: ColumnElement[bool], km: int
) -> int:
    if not event_ids:
        return 0
    near = select(Site.id).where(target, func.ST_DWithin(Site.geom, Event.geom, km * 1000)).exists()
    return int(
        session.scalar(select(func.count()).select_from(Event).where(Event.id.in_(event_ids), near))
        or 0
    )


def _located(since: dt.date) -> Any:
    return and_(Event.geo_precision == 1, Event.geom.is_not(None), Event.event_date >= since)


def correlate(session: Session, since: dt.date, baseline_n: int = 4000) -> list[Row]:
    acled = select(Source.id).where(Source.slug == "acled").scalar_subquery()
    baseline = list(
        session.scalars(
            select(Event.id)
            .where(_located(since), Event.source_id == acled)
            .order_by(func.md5(cast(Event.id, Text)))  # stable pseudo-random sample
            .limit(baseline_n)
        )
    )
    base: dict[tuple[str, int], float] = {}
    for tname, target in TARGETS.items():
        for km in RADII_KM:
            base[(tname, km)] = _share_near(session, baseline, target, km) / max(len(baseline), 1)
    rows: list[Row] = []
    for topic, where in TOPICS.items():
        ids = list(session.scalars(select(Event.id).where(where, _located(since))))
        for tname, target in TARGETS.items():
            for km in RADII_KM:
                rows.append(Row(topic, tname, km, len(ids), _share_near(session, ids, target, km),
                                base[(tname, km)]))  # fmt: skip
    log.info("baseline: %d ACLED events located to a town since %s", len(baseline), since)
    return rows


def nearby(
    session: Session, lon: float, lat: float, km: float = 5, limit: int = 10
) -> list[dict[str, Any]]:
    """Mapped sites within ``km`` of a point, nearest first (for drill-down)."""
    point = func.ST_GeogFromText(f"SRID=4326;POINT({lon} {lat})")
    dist = func.ST_Distance(Site.geom, point)
    rows = session.execute(
        select(Site, dist)
        .where(
            func.ST_DWithin(Site.geom, point, km * 1000),
            Site.major.is_(True) | (Site.feature == "Prison"),
        )
        .order_by(dist)
        .limit(limit)
    ).all()
    return [
        {"name": s.name, "feature": s.feature, "category": s.category, "km": round(d / 1000, 2),
         "origin": s.origin}
        for s, d in rows
    ]  # fmt: skip


def report(rows: list[Row]) -> str:
    out = []
    for topic in TOPICS:
        sub = [r for r in rows if r.topic == topic]
        if not sub:
            continue
        out.append(f"\n{topic} ({sub[0].events} events located to a town or better)")
        out.append(f"  {'target':<70} {'km':>3} {'topic':>7} {'baseline':>9} {'lift':>6}")
        for r in sub:
            lift = f"{r.lift:.1f}x" if r.lift is not None else "—"
            out.append(
                f"  {r.target:<70} {r.km:>3} {r.share:>6.0%} {r.baseline_share:>9.0%} {lift:>6}"
            )
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.analytics.infrastructure")
    parser.add_argument("--since", type=dt.date.fromisoformat, default=dt.date(2024, 1, 1))
    parser.add_argument("--baseline", type=int, default=4000, help="baseline sample size")
    args = parser.parse_args(argv)
    configure_logging(get_settings().log_level)
    with session_factory()() as session:
        rows = correlate(session, args.since, args.baseline)
    print(report(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
