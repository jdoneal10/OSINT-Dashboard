"""TCO-side route indicators (PLAN.md decision 21): share of flow per node, change points and
displacement pairs, computed on request from stored data (``app.analytics.routes``)."""

from __future__ import annotations

import datetime as dt
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.analytics import routes
from app.db.session import get_session

router = APIRouter(prefix="/routes", tags=["route indicators"])
DB = Annotated[Session, Depends(get_session)]


class FamilyOut(BaseModel):
    slug: str
    label: str
    unit: str
    groups: list[str]
    group_names: dict[str, str]  # display name per group: a drug type, "All", or a state


class NodeSeries(BaseModel):
    slug: str
    name: str
    tested: bool  # mean share high enough to test for change points
    shares: list[float | None]
    weight_shares: list[float | None] | None = None  # CBP seizures: share of seizure weight


class ChangeOut(BaseModel):
    node: str
    month: dt.date
    before: float
    after: float
    delta: float


class DisplacementOut(BaseModel):
    node: str
    month: dt.date
    drop: float
    gains: list[tuple[str, float]]


class IndicatorOut(BaseModel):
    family: FamilyOut
    group: str
    months: list[dt.date]
    totals: list[float]
    nodes: list[NodeSeries]
    changes: list[ChangeOut]
    displacements: list[DisplacementOut]
    method: str
    notices: list[str]


def _family(f: routes.Family, states: dict[str, str]) -> FamilyOut:
    def name(g: str) -> str:
        if g == "all":
            return "All of Mexico" if f.slug in routes.METHOD_FIELDS else "All"
        return states.get(g) or routes.GROUP_NAMES.get(g) or g[:1].upper() + g[1:]

    return FamilyOut(
        slug=f.slug,
        label=f.label,
        unit=f.unit,
        groups=list(f.groups),
        group_names={g: name(g) for g in f.groups},
    )


def _states(session: Session) -> dict[str, str]:
    return routes.names(session, routes.CORRIDOR_STATES)


METHOD = (
    f"Each node's share of the family's monthly total. Change points: penalized mean-shift "
    f"segmentation, segments of at least {routes.MIN_SEGMENT} months, shifts of at least "
    f"{round(routes.MIN_SHIFT * 100)} percentage points of share. Displacement: other nodes "
    f"whose share rose over the "
    f"{routes.WINDOW} months after a fall."
)


@router.get("/families", response_model=list[FamilyOut])
def families(session: DB) -> list[FamilyOut]:
    states = _states(session)
    return [_family(f, states) for f in routes.FAMILIES.values()]


@router.get("/indicators", response_model=IndicatorOut)
def indicators(
    session: DB,
    family: Annotated[str, Query()],
    group: Annotated[str, Query(description="drug type, or 'all'")] = "all",
) -> IndicatorOut:
    fam = routes.FAMILIES.get(family)
    if fam is None:
        raise HTTPException(404, f"unknown family {family!r}")
    if group not in fam.groups:
        raise HTTPException(422, f"group must be one of {list(fam.groups)}")
    ind = routes.indicator(session, family, group)
    order = sorted(ind.shares, key=lambda n: -sum(s or 0.0 for s in ind.shares[n]))
    return IndicatorOut(
        family=_family(fam, _states(session)),
        group=group,
        months=ind.months,
        totals=ind.totals,
        nodes=[
            NodeSeries(
                slug=n,
                name=ind.names[n],
                tested=n in ind.tested,
                shares=ind.shares[n],
                weight_shares=ind.weight_shares.get(n) if ind.weight_shares else None,
            )
            for n in order
        ],
        changes=[
            ChangeOut(node=c.node, month=c.month, before=c.before, after=c.after, delta=c.delta)
            for c in ind.changes
        ],
        displacements=[
            DisplacementOut(node=d.node, month=d.month, drop=d.drop, gains=d.gains)
            for d in ind.displacements
        ],
        method=METHOD,
        notices=ind.notices,
    )
