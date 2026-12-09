"""Precursor panel (IR 4; ADR 0019): UN Comtrade trade for the watchlist's HS codes, beside
the seizures reported for precursor chemicals.

Comtrade is country-level: it shows origins and trends, never ports or importers. A "mirror
gap" (a partner reports exports to Mexico that Mexico does not report importing) is a cue to
examine, not evidence of diversion. Figures carry "Source: UN Comtrade" wherever shown.
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analytics import trade as analysis
from app.db.models import (
    WATCHLIST_IR,
    WATCHLIST_ROLES,
    ReferenceArea,
    Seizure,
    TradeFlow,
    WatchlistItem,
)
from app.db.session import get_session
from app.enrich.seizure_groups import family as seizure_family

router = APIRouter(prefix="/precursors", tags=["precursors"])
DB = Annotated[Session, Depends(get_session)]

MEXICO = "MEX"
WORLD = "W00"
MIRRORS = analysis.MIRRORS
TOP_PARTNERS = 6

NOTICES = [
    "Source: UN Comtrade. Country-level customs statistics: origins and trends, not ports or "
    "importers.",
    "Basket HS codes are mostly legitimate trade; only codes marked specific name the item.",
    "Controlled chemicals are often misdeclared, so an absence in the data proves nothing.",
    "Traffickers re-route (for example through other countries or ports), so a fall from one "
    "origin may be displacement rather than success.",
    "A mirror gap (a partner reports exports Mexico does not report importing) is a cue to "
    "examine: Mexico may file the goods under other codes or withhold them as confidential.",
]


class ItemOut(BaseModel):
    slug: str
    name: str
    role: str
    ir: int
    cas_number: str | None
    control_status: str | None
    notes: str | None
    sources: list[dict[str, Any]]


class CodeOut(BaseModel):
    hs_code: str
    hs_specific: bool  # true if any item's subheading names it
    roles: list[str]
    items: list[ItemOut]
    mexico_reports: bool  # Mexico reported any import under this code
    mirror_reports: list[str]  # partners reporting exports to Mexico under this code
    mirror_gap: bool  # partners report trade and Mexico reports none
    last_period: dt.date | None
    mexico_last_12m_usd: float | None


def _items(session: Session) -> dict[str, list[WatchlistItem]]:
    by_code: dict[str, list[WatchlistItem]] = defaultdict(list)
    for item in session.scalars(
        select(WatchlistItem).where(WatchlistItem.hs_code.is_not(None)).order_by(WatchlistItem.name)
    ):
        by_code[item.hs_code or ""].append(item)
    return by_code


def _item_out(item: WatchlistItem) -> ItemOut:
    return ItemOut(
        slug=item.slug,
        name=item.name,
        role=item.role,
        ir=WATCHLIST_IR[item.role],
        cas_number=item.cas_number,
        control_status=item.control_status,
        notes=item.notes,
        sources=item.sources,
    )


@router.get("/codes", response_model=list[CodeOut])
def codes(session: DB) -> list[CodeOut]:
    """Watchlist HS codes with the trade coverage each has."""
    by_code = _items(session)
    coverage = session.execute(
        select(TradeFlow.hs_code, TradeFlow.reporter_iso3, func.max(TradeFlow.period)).group_by(
            TradeFlow.hs_code, TradeFlow.reporter_iso3
        )
    ).all()
    reporters: dict[str, set[str]] = defaultdict(set)
    last: dict[str, dt.date] = {}
    for code, reporter, period in coverage:
        reporters[code].add(reporter)
        if reporter == MEXICO:
            last[code] = period
    totals: dict[str, float] = {}
    for code, period in last.items():
        start = (period.replace(day=1) - dt.timedelta(days=330)).replace(day=1)
        totals[code] = float(
            session.scalar(
                select(func.sum(TradeFlow.trade_value_usd)).where(
                    TradeFlow.hs_code == code,
                    TradeFlow.reporter_iso3 == MEXICO,
                    TradeFlow.partner_iso3 == WORLD,
                    TradeFlow.period > start,
                )
            )
            or 0.0
        )
    out: list[CodeOut] = []
    for code, items in by_code.items():
        mirrors = sorted(reporters[code] & set(MIRRORS))
        mexico = MEXICO in reporters[code]
        out.append(
            CodeOut(
                hs_code=code,
                hs_specific=any(i.hs_specific for i in items),
                roles=sorted({i.role for i in items}),
                items=[_item_out(i) for i in items],
                mexico_reports=mexico,
                mirror_reports=mirrors,
                mirror_gap=bool(mirrors) and not mexico,
                last_period=last.get(code),
                mexico_last_12m_usd=totals.get(code),
            )
        )
    return sorted(out, key=lambda c: c.hs_code)


class Series(BaseModel):
    name: str
    values: list[float | None]


class EventOut(BaseModel):
    slug: str
    date: dt.date
    country: str
    title: str
    summary: str
    sources: list[dict[str, str]]


def _events(session: Session, codes: list[str]) -> list[EventOut]:
    return [EventOut(**vars(e)) for e in analysis.events_for(session, codes)]


class SeizureRow(BaseModel):
    id: int
    date: dt.date
    substance: str
    quantity: float | None
    unit: str | None
    state: str | None


class TradeOut(BaseModel):
    hs_code: str
    measure: str
    unit: str
    periods: list[str]  # "2024" or "2024-03"
    imports_by_partner: list[Series]  # Mexico-reported, top partners plus "Other"
    mexico_total: Series
    mirror: list[Series]  # partner-reported exports to Mexico
    events: list[EventOut]
    seizures: list[SeizureRow]
    notices: list[str]


def _key(period: dt.date, by: str) -> str:
    return f"{period.year}" if by == "year" else f"{period:%Y-%m}"


@router.get("/trade", response_model=TradeOut)
def trade(
    session: DB,
    hs: Annotated[str, Query(pattern=r"^\d{4}(\.\d{2})?$")],
    measure: Literal["usd", "kg"] = "usd",
    by: Literal["year", "month"] = "year",
) -> TradeOut:
    if hs not in _items(session):
        raise HTTPException(404, f"{hs} is not a watchlist HS code")
    value = TradeFlow.trade_value_usd if measure == "usd" else TradeFlow.net_weight_kg
    rows = session.execute(
        select(TradeFlow.reporter_iso3, TradeFlow.partner_iso3, TradeFlow.period, value).where(
            TradeFlow.hs_code == hs
        )
    ).all()
    periods = sorted({_key(r[2], by) for r in rows})
    index = {p: i for i, p in enumerate(periods)}

    def blank() -> list[float | None]:
        return [None] * len(periods)

    partner_series: dict[str, list[float | None]] = defaultdict(blank)
    world = blank()
    mirror: dict[str, list[float | None]] = defaultdict(blank)
    for reporter, partner, period, v in rows:
        if v is None:
            continue
        i, x = index[_key(period, by)], float(v)
        if reporter == MEXICO and partner == WORLD:
            world[i] = (world[i] or 0.0) + x
        elif reporter == MEXICO:
            partner_series[partner][i] = (partner_series[partner][i] or 0.0) + x
        elif partner == MEXICO:
            mirror[reporter][i] = (mirror[reporter][i] or 0.0) + x
    ranked = sorted(partner_series, key=lambda p: -sum(v or 0.0 for v in partner_series[p]))
    top, rest = ranked[:TOP_PARTNERS], ranked[TOP_PARTNERS:]
    imports = [Series(name=p, values=partner_series[p]) for p in top]
    if rest:
        other = [
            sum(partner_series[p][i] or 0.0 for p in rest) or None for i in range(len(periods))
        ]
        imports.append(Series(name="Other", values=other))
    return TradeOut(
        hs_code=hs,
        measure=measure,
        unit="USD" if measure == "usd" else "kg",
        periods=periods,
        imports_by_partner=imports,
        mexico_total=Series(name="Mexico, all partners", values=world),
        mirror=[
            Series(name=f"{r} reports exports to Mexico", values=mirror[r]) for r in sorted(mirror)
        ],
        events=_events(session, [hs]),
        seizures=precursor_seizures(session),
        notices=NOTICES,
    )


# --------------------------------------------------------------------------- analysis


class ChangeOut(BaseModel):
    partner: str
    quarter: str
    before: float
    after: float


class GainOut(BaseModel):
    partner: str
    rise: float


class DisplacementOut(BaseModel):
    partner: str
    quarter: str
    drop: float
    gains: list[GainOut]


class OriginOut(BaseModel):
    measure: str
    quarters: list[str]  # "2024-Q1"; quarters with no imports are left out
    shares: list[Series]  # tested partners, then "Other"
    tested: list[str]
    changes: list[ChangeOut]
    displacements: list[DisplacementOut]


class GapOut(BaseModel):
    year: int
    partner: str
    mexico_reported: float
    partner_reported: float
    ratio: float | None
    flag: bool


class OutlierOut(BaseModel):
    period: str
    partner: str
    kg: float
    usd: float
    usd_per_kg: float
    z: float


class UnitValuesOut(BaseModel):
    median_usd_per_kg: float | None
    rows: int
    years: list[int]
    yearly: list[Series]  # median USD/kg per year, top partners by weight
    outliers: list[OutlierOut]


class AnalysisOut(BaseModel):
    hs_code: str
    origin: OriginOut
    mirror: list[GapOut]
    unit_values: UnitValuesOut
    events: list[EventOut]
    notices: list[str]


def _q(d: dt.date) -> str:
    return f"{d.year}-Q{(d.month - 1) // 3 + 1}"


def _gaps(points: list[analysis.GapPoint]) -> list[GapOut]:
    return [
        GapOut(
            year=g.year,
            partner=g.partner,
            mexico_reported=g.mexico_reported,
            partner_reported=g.partner_reported,
            ratio=g.ratio,
            flag=g.flag,
        )
        for g in points
    ]


def _origin(o: analysis.OriginShifts) -> OriginOut:
    shown = o.tested or sorted(o.shares, key=lambda p: -sum(v or 0.0 for v in o.shares[p]))[:3]
    rest = [p for p in o.shares if p not in shown]
    shares = [Series(name=p, values=o.shares[p]) for p in shown]
    if rest:
        shares.append(
            Series(
                name="Other",
                values=[sum(o.shares[p][i] or 0.0 for p in rest) for i in range(len(o.quarters))],
            )
        )
    return OriginOut(
        measure=o.measure,
        quarters=[_q(q) for q in o.quarters],
        shares=shares,
        tested=o.tested,
        changes=[
            ChangeOut(partner=c.node, quarter=_q(c.month), before=c.before, after=c.after)
            for c in o.changes
        ],
        displacements=[
            DisplacementOut(
                partner=d.node,
                quarter=_q(d.month),
                drop=d.drop,
                gains=[GainOut(partner=n, rise=r) for n, r in d.gains],
            )
            for d in o.displacements
            if d.gains
        ],
    )


def _unit_values(u: analysis.UnitValues, limit: int = 15) -> UnitValuesOut:
    years = sorted({y for series in u.yearly.values() for y in series})
    return UnitValuesOut(
        median_usd_per_kg=u.median_usd_per_kg,
        rows=u.rows,
        years=years,
        yearly=[Series(name=p, values=[s.get(y) for y in years]) for p, s in u.yearly.items()],
        outliers=[
            OutlierOut(
                period=f"{v.period:%Y-%m}",
                partner=v.partner,
                kg=v.kg,
                usd=v.usd,
                usd_per_kg=v.usd_per_kg,
                z=v.z,
            )
            for v in u.outliers[:limit]
        ],
    )


@router.get("/analysis", response_model=AnalysisOut)
def analysis_for_code(
    session: DB,
    hs: Annotated[str, Query(pattern=r"^\d{4}(\.\d{2})?$")],
    measure: Literal["usd", "kg"] = "usd",
) -> AnalysisOut:
    """Origin shifts, mirror gaps, unit values and policy events for one HS code."""
    if hs not in _items(session):
        raise HTTPException(404, f"{hs} is not a watchlist HS code")
    return AnalysisOut(
        hs_code=hs,
        origin=_origin(analysis.origin_shifts(session, hs, measure)),
        mirror=_gaps(analysis.mirror_gaps(session, [hs])),
        unit_values=_unit_values(analysis.unit_values(session, hs)),
        events=_events(session, [hs]),
        notices=analysis.NOTICES,
    )


class CodeTotal(BaseModel):
    hs_code: str
    names: list[str]
    total: float


class RoleOut(BaseModel):
    role: str
    ir: int
    measure: str
    unit: str
    codes: list[str]
    years: list[int]
    partial_years: list[int]
    imports_by_partner: list[Series]
    by_code: list[CodeTotal]  # which codes carry the total, largest first
    mirror: list[GapOut]
    events: list[EventOut]
    notices: list[str]


@router.get("/roles/{role}", response_model=RoleOut)
def role_totals(
    session: DB,
    role: str,
    measure: Literal["usd", "kg"] = "usd",
    specific_only: bool = True,
) -> RoleOut:
    """Mexico's imports by origin summed over one role's HS codes (IR 8 drone components,
    firearms, mining hardware), with the mirror comparison for the same codes."""
    if role not in WATCHLIST_ROLES:
        raise HTTPException(404, f"unknown role {role!r}")
    r = analysis.role_imports(session, role, measure, specific_only=specific_only)
    items = _items(session)
    return RoleOut(
        role=role,
        ir=WATCHLIST_IR[role],
        measure=measure,
        unit="USD" if measure == "usd" else "kg",
        codes=r.codes,
        years=r.years,
        partial_years=r.partial_years,
        imports_by_partner=[Series(name=p, values=list(v)) for p, v in r.series.items()],
        by_code=[
            CodeTotal(hs_code=c, names=[i.name for i in items.get(c, [])], total=t)
            for c, t in r.by_code.items()
        ],
        mirror=_gaps(analysis.mirror_gaps(session, r.codes)),
        events=_events(session, r.codes),
        notices=analysis.NOTICES,
    )


def precursor_seizures(session: Session, limit: int = 25) -> list[SeizureRow]:
    """Recent seizures of precursor chemicals, each counted once (ADR 0017)."""
    states = dict(
        session.execute(
            select(ReferenceArea.admin1_code, ReferenceArea.name).where(
                ReferenceArea.area_type == "admin1"
            )
        ).all()
    )
    rows = session.scalars(
        select(Seizure)
        .where(Seizure.duplicate_of_id.is_(None))
        .order_by(Seizure.seizure_date.desc(), Seizure.id.desc())
    )
    out: list[SeizureRow] = []
    for s in rows:
        if seizure_family(s.substance) != "precursor":
            continue
        out.append(
            SeizureRow(
                id=s.id,
                date=s.seizure_date,
                substance=s.substance,
                quantity=float(s.quantity) if s.quantity is not None else None,
                unit=s.unit,
                state=states.get(s.admin1_code or "") if s.admin1_code else None,
            )
        )
        if len(out) >= limit:
            break
    return out
