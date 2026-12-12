"""Southbound firearms (IR 5): ATF's published trace counts for firearms recovered in Mexico
(ADR 0019 part 4). Served from the newest stored edition, with the previous edition's totals so
revisions show. Shares, not counts, carry the analysis: counts depend on how many recoveries
Mexican authorities submit for tracing."""

from __future__ import annotations

import datetime as dt
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import FirearmTrace
from app.db.session import get_session
from app.ingest.atf import SOURCE_ROWS, TYPE_ROWS, US_SOURCED

router = APIRouter(prefix="/firearms", tags=["southbound firearms"])
DB = Annotated[Session, Depends(get_session)]

LABELS = {cat: label for label, cat in {**SOURCE_ROWS, **TYPE_ROWS}.items()}
SOURCE_ORDER = list(SOURCE_ROWS.values())
TYPE_ORDER = list(TYPE_ROWS.values())

CAVEATS = [
    "ATF: firearms selected for tracing are not a random sample and do not represent all "
    "firearms used in crime; not all firearms traced were used in crime.",
    "Counts depend on how many recovered firearms Mexican authorities submit for tracing, so "
    "read the shares (U.S.-sourced share, type mix) rather than raw counts as volume.",
    "Firearms are filed by year of recovery, so each new edition revises earlier years; "
    "every edition is kept, and the newest is shown.",
    "'Undetermined source' means the trace request lacked the details ATF needs, not that the "
    "firearm came from outside the United States.",
    "Recovered firearms only. Nothing here describes ATF or partner operations, cases or "
    "positions (hard rule 4); the trace-outcome table is not stored.",
]


class Category(BaseModel):
    category: str
    label: str
    values: list[int]


class Previous(BaseModel):
    as_of: dt.date
    totals: dict[int, int]  # year -> total traced in that edition


class TracesOut(BaseModel):
    title: str
    as_of: dt.date
    url: str | None
    editions: list[dt.date]
    years: list[int]
    totals: list[int]
    us_sourced_share: list[float]
    source: list[Category]
    types: list[Category]
    previous: Previous | None
    caveats: list[str]
    attribution: str


def _rows(session: Session, as_of: dt.date) -> list[FirearmTrace]:
    return list(
        session.scalars(
            select(FirearmTrace).where(
                FirearmTrace.recovery_country == "MX", FirearmTrace.as_of == as_of
            )
        )
    )


@router.get("/traces", response_model=TracesOut)
def traces(session: DB) -> TracesOut:
    editions = sorted(
        set(
            session.scalars(select(FirearmTrace.as_of).where(FirearmTrace.recovery_country == "MX"))
        ),
        reverse=True,
    )
    if not editions:
        raise HTTPException(404, "no ATF Mexico trace edition imported yet")
    rows = _rows(session, editions[0])
    years = sorted({r.year for r in rows})
    counts = {(r.table_name, r.category, r.year): r.traces for r in rows}

    def series(table: str, order: list[str]) -> list[Category]:
        return [
            Category(
                category=c,
                label=LABELS[c],
                values=[counts.get((table, c, y), 0) for y in years],
            )
            for c in order
        ]

    totals = [counts.get(("source", "total", y), 0) for y in years]
    us = [sum(counts.get(("source", c, y), 0) for c in US_SOURCED) for y in years]
    previous = None
    if len(editions) > 1:
        prior = _rows(session, editions[1])
        previous = Previous(
            as_of=editions[1],
            totals={
                r.year: r.traces
                for r in prior
                if r.table_name == "source" and r.category == "total"
            },
        )
    title = rows[0].report_title
    return TracesOut(
        title=title,
        as_of=editions[0],
        url=rows[0].source_url,
        editions=editions,
        years=years,
        totals=totals,
        us_sourced_share=[u / t if t else 0.0 for u, t in zip(us, totals, strict=True)],
        source=series("source", SOURCE_ORDER),
        types=series("type", TYPE_ORDER),
        previous=previous,
        caveats=CAVEATS,
        attribution=f"Source: ATF, {title} (as of {editions[0]:%d %B %Y}).",
    )
