"""Priority-topic panels (ADR 0009): unmanned systems and electricity theft.

The electricity panel shows ADR 0014's layers side by side and never merged: reported grid
interactions and indicators. Municipal assessments (layer 3) are not built yet.

Counts describe reported events only; they track what sources report, not underlying
activity. The escalation ladder applies the owner framework (owner judgment) to each event's
reported platform and payload; see ``app.analytics.priority``.
"""

from __future__ import annotations

import datetime as dt
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.analytics.priority import (
    TopicSummary,
    energy_summary,
    grid_summary,
    indicator_summary,
    uxs_summary,
)
from app.db.session import get_session
from app.reports import drone_export

router = APIRouter(prefix="/priority", tags=["priority"])
DB = Annotated[Session, Depends(get_session)]

CAVEAT = (
    "Counts of reported events, not of underlying activity: they rise and fall with source "
    "coverage and media attention."
)
LADDER_NOTE = (
    "Rungs derive from the owner framework (owner judgment) applied to each event's reported "
    "platform, payloads and capabilities; each event counts once, at its highest rung. Rungs "
    "6-8 count only what a source reports, and older verdicts predate that field, so their "
    "counts are a floor."
)


class MonthRow(BaseModel):
    month: str
    counts: dict[str, int]


class LadderOut(BaseModel):
    rung: int
    label: str
    captured: bool
    use: int
    capability: int
    first_seen: dt.date | None
    last_seen: dt.date | None


class TopicOut(BaseModel):
    total: int
    sources: int
    acled_events: int  # ACLED-derived events in the view (ACLED attribution required)
    months: list[MonthRow]
    breakdown: dict[str, dict[str, int]]
    states: dict[str, int]
    caveat: str = CAVEAT


INDICATOR_NOTE = (
    "Indicators are reported facts that suggest electricity theft without claiming it "
    "(indicator, not a theft claim). They never make a record a theft case. Fuel theft is "
    "an indicator by owner judgment (the owner framework holds that networks tapping "
    "pipelines also tap the grid); fuel theft itself is not electricity theft."
)


class UxsOut(TopicOut):
    ladder: list[LadderOut]
    ladder_note: str = LADDER_NOTE


class ElectricityOut(BaseModel):
    reported: TopicOut  # layer 1: reported grid interactions, theft as one kind
    indicators: TopicOut  # layer 2: indicator, not a theft claim
    indicator_note: str = INDICATOR_NOTE


def _topic(s: TopicSummary) -> dict[str, object]:
    return {
        "total": s.total,
        "sources": s.sources,
        "acled_events": s.acled_events,
        "months": [MonthRow(month=m, counts=dict(c)) for m, c in sorted(s.months.items())],
        "breakdown": {k: dict(c.most_common()) for k, c in s.breakdown.items()},
        "states": dict(s.states.most_common()),
    }


@router.get("/uxs", response_model=UxsOut)
def uxs(
    session: DB,
    start: dt.date | None = None,
    end: dt.date | None = None,
    include_out_of_aoi: Annotated[bool, Query()] = False,
) -> UxsOut:
    s = uxs_summary(session, start, end, include_out_of_aoi)
    ladder = [LadderOut(**vars(row)) for row in s.ladder]
    return UxsOut(**_topic(s), ladder=ladder)


@router.get("/uxs/export.csv", response_class=Response)
def uxs_export(
    session: DB,
    start: dt.date | None = None,
    end: dt.date | None = None,
    include_out_of_aoi: Annotated[bool, Query()] = False,
) -> Response:
    """News-derived drone records as a dated CSV with citations (ACLED excluded, ADR 0006)."""
    now = dt.datetime.now(dt.UTC)
    rows = drone_export.drone_rows(session, start, end, include_out_of_aoi, now)
    name = drone_export.export_name(now.date())
    return Response(
        content=drone_export.to_csv(rows),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.get("/energy-theft", response_model=TopicOut)
def energy_theft(
    session: DB,
    start: dt.date | None = None,
    end: dt.date | None = None,
    include_out_of_aoi: Annotated[bool, Query()] = False,
) -> TopicOut:
    return TopicOut(**_topic(energy_summary(session, start, end, include_out_of_aoi)))


@router.get("/electricity", response_model=ElectricityOut)
def electricity(
    session: DB,
    start: dt.date | None = None,
    end: dt.date | None = None,
    include_out_of_aoi: Annotated[bool, Query()] = False,
) -> ElectricityOut:
    """IR 9 by ADR 0014 layer; each layer is counted on its own."""
    return ElectricityOut(
        reported=TopicOut(**_topic(grid_summary(session, start, end, include_out_of_aoi))),
        indicators=TopicOut(**_topic(indicator_summary(session, start, end, include_out_of_aoi))),
    )
