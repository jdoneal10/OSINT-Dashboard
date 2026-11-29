"""Emerging-pattern candidates (ADR 0015, IR 7): read-only.

Candidates are detector output for the owner's review. None is a finding, and none is an
indicator until the owner writes it into framework §4 (hard rule 2). Counts are of reported
records, which rise and fall with coverage.
"""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analytics import patterns
from app.db.models import PATTERN_KINDS, PATTERN_TOPICS, PatternCandidate
from app.db.session import get_session

router = APIRouter(prefix="/patterns", tags=["patterns"])
DB = Annotated[Session, Depends(get_session)]

CAVEAT = (
    "Candidates, not findings: patterns in what sources report, for the owner's review. Counts "
    "follow coverage and media attention. A candidate becomes an indicator only when the owner "
    "writes it into framework §4 (ADR 0015)."
)
THRESHOLDS = (
    f"Each candidate rests on at least {patterns.MIN_SOURCES} independent sources and "
    f"{patterns.MIN_SPREAD} distinct places or dates. Firsts and shares compare the last "
    f"{patterns.RECENT_DAYS} days with the {patterns.BASELINE_DAYS} before; phrases compare the "
    f"last {patterns.TERM_RECENT_DAYS} days with each corpus's own history."
)


class CandidateOut(BaseModel):
    id: int
    topic: str
    kind: str
    key: str
    scope: str
    label: str
    score: float
    evidence: dict[str, Any]
    as_of: dt.date
    active: bool
    status: str
    first_detected_at: dt.datetime
    last_detected_at: dt.datetime


class BaselineOut(BaseModel):
    baseline: int
    recent: int
    needed: int


class CandidatesOut(BaseModel):
    items: list[CandidateOut]
    as_of: dt.date | None
    acled_events: int  # candidates resting on ACLED records (the view then needs attribution)
    term_baselines: dict[str, dict[str, BaselineOut]]  # topic -> corpus -> layer 2 baseline
    caveat: str = CAVEAT
    thresholds: str = THRESHOLDS


@router.get("/candidates", response_model=CandidatesOut)
def candidates(
    session: DB,
    topic: Annotated[list[str] | None, Query(description=f"one of {PATTERN_TOPICS}")] = None,
    kind: Annotated[list[str] | None, Query(description=f"one of {PATTERN_KINDS}")] = None,
    include_inactive: bool = False,
) -> CandidatesOut:
    stmt = select(PatternCandidate)
    if not include_inactive:
        stmt = stmt.where(PatternCandidate.active.is_(True))
    if topic:
        stmt = stmt.where(PatternCandidate.topic.in_(topic))
    if kind:
        stmt = stmt.where(PatternCandidate.kind.in_(kind))
    rows = list(
        session.scalars(
            stmt.order_by(
                PatternCandidate.topic, PatternCandidate.kind, PatternCandidate.score.desc()
            )
        )
    )
    as_of = session.scalar(select(func.max(PatternCandidate.as_of)))
    acled = sum(1 for r in rows if r.evidence.get("acled_records", 0))
    today = as_of or dt.datetime.now(dt.UTC).date()
    baselines = {
        t: {
            corpus: BaselineOut(**counts)
            for corpus, counts in patterns.baseline_status(
                patterns.load_records(session, t, today), today
            ).items()
        }
        for t in (topic or list(PATTERN_TOPICS))
    }
    return CandidatesOut(
        items=[CandidateOut.model_validate(r, from_attributes=True) for r in rows],
        as_of=as_of,
        acled_events=acled,
        term_baselines=baselines,
    )
