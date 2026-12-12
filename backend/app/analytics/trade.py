"""Comtrade analytics for the precursor panel (IR 4, IR 8; ADR 0019 amendment 1).

Four views of the trade rows the Comtrade ingester stores, all local (no API calls):

- **Origin shifts.** Each partner's share of Mexico's reported imports of one HS code, by
  quarter, with the same penalized change-point test as the route indicators
  (``app.analytics.routes``). Quarters, not months: chemical imports arrive in lumps, and most
  months carry one or two shipments. Quarters with no imports at all are left out of the test.
- **Mirror gaps.** By year and partner, Mexico's reported imports from the partner against
  the partner's reported exports to Mexico, summed over one code or a role's codes. Import
  values include freight and insurance, so a ratio a little above 1 is normal; a ratio far
  below 1, or no Mexican record at all, is the gap. Only years both sides reported in full.
- **Unit values.** USD per kilogram for each partner-month of Mexico's imports of one code,
  scored by a robust z-score of its logarithm against all of that code's rows. A price far
  from the rest can mean a different product, a misdeclared one, or a clerical error.
- **Imports by role.** Mexico's imports by origin, summed over the codes of one watchlist role
  (drone components for IR 8, firearms, mining hardware), by year.

Every result is a cue to examine, never a finding: Comtrade is country-level, basket codes are
mostly legitimate trade, and traffickers misdeclare and re-route (CLAUDE.md analytic
standards). Charts carry "Source: UN Comtrade".

Run: ``cd backend && uv run python -m app.analytics.trade [--hs 2933.39]``.
"""

from __future__ import annotations

import argparse
import datetime as dt
import math
import statistics
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import InstrumentedAttribute, Session

from app.analytics import routes
from app.core.config import get_settings
from app.db.models import TradeFlow, WatchlistItem
from app.db.session import session_factory
from app.reference.load import trade_events

MEXICO = "MEX"
WORLD = "W00"
MIRRORS = ("CHN", "IND", "USA", "DEU", "HKG", "NLD")

ORIGIN_MIN_SIZE = 4  # quarters per segment
ORIGIN_MIN_SHIFT = 0.10  # ten points of share: trade shares swing more than route shares
ORIGIN_MIN_MEAN = 0.05  # partners below this mean share are shown but not tested
ORIGIN_WINDOW = 4  # quarters each side of a change, for displacement
ORIGIN_MIN_QUARTERS = 2 * ORIGIN_MIN_SIZE

GAP_LOW = 0.5  # Mexico records under half of what the partner reports
GAP_MIN_USD = 100_000.0  # partner-reported trade below this is too small to flag

UV_MIN_KG = 1000.0  # smaller lots are mostly reagent-grade chemicals, priced far above bulk
UV_Z = 3.5
UV_MIN_ROWS = 12

Measure = Literal["usd", "kg"]

NOTICES = [
    "Source: UN Comtrade. Country-level customs statistics: origins and trends, not ports or "
    "importers.",
    "Each flag is a cue to examine, not a finding. Basket codes are mostly legitimate trade, "
    "and controlled chemicals are often misdeclared.",
    "Traffickers re-route, so a fall in one origin may be displacement to another origin, "
    "another code or another country of entry.",
    "Hong Kong's reported exports are almost all re-exports of goods made elsewhere, mostly in "
    "China, and Mexico records imports under the country of origin. A Hong Kong mirror gap is "
    "therefore expected; read it with China's figures.",
]


def quarter(d: dt.date) -> dt.date:
    return dt.date(d.year, 3 * ((d.month - 1) // 3) + 1, 1)


def _next_quarter(d: dt.date) -> dt.date:
    return dt.date(d.year + 1, 1, 1) if d.month == 10 else dt.date(d.year, d.month + 3, 1)


def _value(measure: Measure) -> InstrumentedAttribute[Decimal | None]:
    return TradeFlow.trade_value_usd if measure == "usd" else TradeFlow.net_weight_kg


def codes_for_role(session: Session, role: str, *, specific_only: bool = True) -> list[str]:
    stmt = select(WatchlistItem.hs_code).where(
        WatchlistItem.role == role, WatchlistItem.hs_code.is_not(None)
    )
    if specific_only:
        stmt = stmt.where(WatchlistItem.hs_specific.is_(True))
    return sorted({c for c in session.scalars(stmt) if c})


# --------------------------------------------------------------------------- origin shifts


@dataclass
class OriginShifts:
    hs_code: str
    measure: str
    quarters: list[dt.date]  # quarters with any import, in order
    totals: list[float]
    shares: dict[str, list[float | None]]
    tested: list[str] = field(default_factory=list)
    changes: list[routes.Change] = field(default_factory=list)
    displacements: list[routes.Displacement] = field(default_factory=list)


def origin_shifts(session: Session, hs: str, measure: Measure = "usd") -> OriginShifts:
    value = _value(measure)
    rows = session.execute(
        select(TradeFlow.partner_iso3, TradeFlow.period, value).where(
            TradeFlow.hs_code == hs,
            TradeFlow.reporter_iso3 == MEXICO,
            TradeFlow.partner_iso3 != WORLD,
        )
    ).all()
    counts: dict[str, dict[dt.date, float]] = defaultdict(lambda: defaultdict(float))
    for partner, period, v in rows:
        if v is not None and v > 0:
            counts[partner][quarter(period)] += float(v)
    present = sorted({q for series in counts.values() for q in series})
    totals = [sum(series.get(q, 0.0) for series in counts.values()) for q in present]
    shares: dict[str, list[float | None]] = {
        p: [series.get(q, 0.0) / t for q, t in zip(present, totals, strict=True)]
        for p, series in counts.items()
    }
    out = OriginShifts(hs, measure, present, totals, shares)
    if len(present) < ORIGIN_MIN_QUARTERS:
        return out
    for partner, share in sorted(shares.items()):
        if statistics.fmean(s or 0.0 for s in share) < ORIGIN_MIN_MEAN:
            continue
        out.tested.append(partner)
        out.changes.extend(
            routes.changes_for(
                partner,
                present,
                share,
                min_size=ORIGIN_MIN_SIZE,
                min_shift=ORIGIN_MIN_SHIFT,
            )
        )
    out.changes.sort(key=lambda c: (c.month, c.node))
    out.displacements = [
        routes.displacement(c, present, shares, window=ORIGIN_WINDOW)
        for c in out.changes
        if c.delta < 0
    ]
    return out


# --------------------------------------------------------------------------- mirror gaps


@dataclass
class GapPoint:
    year: int
    partner: str
    mexico_reported: float  # USD, Mexico's imports from the partner
    partner_reported: float  # USD, the partner's exports to Mexico
    flag: bool

    @property
    def ratio(self) -> float | None:
        return self.mexico_reported / self.partner_reported if self.partner_reported else None


def complete_years(session: Session) -> dict[str, set[int]]:
    """Years in which each reporter filed all twelve months (any watchlist code)."""
    year = func.extract("year", TradeFlow.period)
    rows = session.execute(
        select(TradeFlow.reporter_iso3, year, func.count(func.distinct(TradeFlow.period)))
        .group_by(TradeFlow.reporter_iso3, year)
        .having(func.count(func.distinct(TradeFlow.period)) == 12)
    ).all()
    out: dict[str, set[int]] = defaultdict(set)
    for reporter, y, _ in rows:
        out[reporter].add(int(y))
    return out


def mirror_gaps(session: Session, codes: Iterable[str]) -> list[GapPoint]:
    codes = list(codes)
    full = complete_years(session)
    rows = session.execute(
        select(
            TradeFlow.reporter_iso3,
            TradeFlow.partner_iso3,
            TradeFlow.period,
            TradeFlow.trade_value_usd,
        ).where(
            TradeFlow.hs_code.in_(codes),
            (
                (TradeFlow.reporter_iso3 == MEXICO) & TradeFlow.partner_iso3.in_(MIRRORS)
                | (TradeFlow.reporter_iso3.in_(MIRRORS) & (TradeFlow.partner_iso3 == MEXICO))
            ),
        )
    ).all()
    mx: dict[tuple[int, str], float] = defaultdict(float)
    partner: dict[tuple[int, str], float] = defaultdict(float)
    for reporter, partner_iso, period, usd in rows:
        if usd is None:
            continue
        if reporter == MEXICO:
            mx[(period.year, partner_iso)] += float(usd)
        else:
            partner[(period.year, reporter)] += float(usd)
    out: list[GapPoint] = []
    for y, p in sorted(set(mx) | set(partner)):
        if y not in full[MEXICO] or y not in full[p]:
            continue
        reported, mirrored = mx.get((y, p), 0.0), partner.get((y, p), 0.0)
        flag = mirrored >= GAP_MIN_USD and reported < GAP_LOW * mirrored
        out.append(GapPoint(y, p, reported, mirrored, flag))
    return out


# --------------------------------------------------------------------------- unit values


@dataclass
class UnitValue:
    period: dt.date
    partner: str
    kg: float
    usd: float
    z: float

    @property
    def usd_per_kg(self) -> float:
        return self.usd / self.kg


@dataclass
class UnitValues:
    hs_code: str
    median_usd_per_kg: float | None
    yearly: dict[str, dict[int, float]]  # partner -> year -> median USD/kg
    outliers: list[UnitValue]
    rows: int


def unit_values(session: Session, hs: str, *, top: int = 5) -> UnitValues:
    rows = session.execute(
        select(
            TradeFlow.period,
            TradeFlow.partner_iso3,
            TradeFlow.net_weight_kg,
            TradeFlow.trade_value_usd,
        ).where(
            TradeFlow.hs_code == hs,
            TradeFlow.reporter_iso3 == MEXICO,
            TradeFlow.partner_iso3 != WORLD,
            TradeFlow.net_weight_kg >= UV_MIN_KG,
            TradeFlow.trade_value_usd > 0,
        )
    ).all()
    values = [
        UnitValue(p, partner, float(kg or 0), float(usd or 0), 0.0) for p, partner, kg, usd in rows
    ]
    if not values:
        return UnitValues(hs, None, {}, [], 0)
    logs = [math.log(v.usd_per_kg) for v in values]
    med = statistics.median(logs)
    mad = statistics.median(abs(x - med) for x in logs)
    outliers: list[UnitValue] = []
    if len(values) >= UV_MIN_ROWS and mad > 0:
        for v, x in zip(values, logs, strict=True):
            v.z = 0.6745 * (x - med) / mad
            if abs(v.z) >= UV_Z:
                outliers.append(v)
    weight: dict[str, float] = defaultdict(float)
    by_year: dict[str, dict[int, list[float]]] = defaultdict(lambda: defaultdict(list))
    for v in values:
        weight[v.partner] += v.kg
        by_year[v.partner][v.period.year].append(v.usd_per_kg)
    leaders = sorted(weight, key=lambda p: -weight[p])[:top]
    yearly = {
        p: {y: statistics.median(xs) for y, xs in sorted(by_year[p].items())} for p in leaders
    }
    outliers.sort(key=lambda v: -abs(v.z))
    return UnitValues(hs, math.exp(med), yearly, outliers, len(values))


# --------------------------------------------------------------------------- imports by role


@dataclass
class RoleImports:
    role: str
    measure: str
    codes: list[str]
    years: list[int]
    partial_years: list[int]  # Mexico had not filed all twelve months
    series: dict[str, list[float]]  # partner (top six, then "Other") -> value per year
    by_code: dict[str, float]  # each code's total over all years, largest first


def role_imports(
    session: Session,
    role: str,
    measure: Measure = "usd",
    *,
    specific_only: bool = True,
    top: int = 6,
) -> RoleImports:
    codes = codes_for_role(session, role, specific_only=specific_only)
    value = _value(measure)
    rows = session.execute(
        select(TradeFlow.partner_iso3, TradeFlow.period, TradeFlow.hs_code, value).where(
            TradeFlow.hs_code.in_(codes),
            TradeFlow.reporter_iso3 == MEXICO,
            TradeFlow.partner_iso3 != WORLD,
        )
    ).all()
    sums: dict[str, dict[int, float]] = defaultdict(lambda: defaultdict(float))
    by_code: dict[str, float] = defaultdict(float)
    for partner, period, hs, v in rows:
        if v is not None:
            sums[partner][period.year] += float(v)
            by_code[hs] += float(v)
    years = sorted({y for s in sums.values() for y in s})
    ranked = sorted(sums, key=lambda p: -sum(sums[p].values()))
    series = {p: [sums[p].get(y, 0.0) for y in years] for p in ranked[:top]}
    rest = ranked[top:]
    if rest:
        series["Other"] = [sum(sums[p].get(y, 0.0) for p in rest) for y in years]
    full = complete_years(session)[MEXICO]
    partial = [y for y in years if y not in full]
    ranked_codes = dict(sorted(by_code.items(), key=lambda kv: -kv[1]))
    return RoleImports(role, measure, codes, years, partial, series, ranked_codes)


# --------------------------------------------------------------------------- policy events


@dataclass
class EventMark:
    slug: str
    date: dt.date
    country: str
    title: str
    summary: str
    sources: list[dict[str, str]]


def events_for(session: Session, codes: Iterable[str]) -> list[EventMark]:
    """Cited policy events (``trade_events.yaml``) that concern any of these HS codes."""
    wanted = set(codes)
    file = trade_events(get_settings().reference_dir)
    if file is None:
        return []
    items = session.execute(
        select(WatchlistItem.slug, WatchlistItem.role, WatchlistItem.hs_code).where(
            WatchlistItem.hs_code.is_not(None)
        )
    ).all()
    by_slug = {slug: hs for slug, _, hs in items}
    by_role: dict[str, set[str]] = defaultdict(set)
    for _, role, hs in items:
        if hs:
            by_role[role].add(hs)
    out: list[EventMark] = []
    for e in file.events:
        hit = {by_slug.get(s) for s in e.applies_to.items}
        for role in e.applies_to.roles:
            hit |= by_role[role]
        if hit & wanted:
            out.append(
                EventMark(
                    e.slug,
                    e.date,
                    e.country,
                    e.title,
                    e.summary,
                    [
                        {"title": s.title, "publisher": s.publisher, "url": str(s.url)}
                        for s in e.sources
                    ],
                )
            )
    return sorted(out, key=lambda m: m.date)


# --------------------------------------------------------------------------- CLI


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.analytics.trade")
    parser.add_argument("--hs", help="one watchlist HS code; default every code Mexico reports")
    parser.add_argument("--measure", choices=("usd", "kg"), default="usd")
    args = parser.parse_args(argv)
    with session_factory()() as session:
        if args.hs:
            codes = [args.hs]
        else:
            codes = sorted(
                set(
                    session.scalars(
                        select(TradeFlow.hs_code).where(TradeFlow.reporter_iso3 == MEXICO)
                    )
                )
                & {c for c in session.scalars(select(WatchlistItem.hs_code)) if c}
            )
        for hs in codes:
            shifts = origin_shifts(session, hs, args.measure)
            gaps = [g for g in mirror_gaps(session, [hs]) if g.flag]
            uv = unit_values(session, hs)
            if not (shifts.changes or gaps or uv.outliers):
                continue
            print(f"\n{hs}  ({len(shifts.quarters)} quarters with imports, {uv.rows} priced rows)")
            for c in shifts.changes:
                print(f"  {c.month:%Y-%m} {c.node}: share {c.before:.0%} -> {c.after:.0%}")
            for d in shifts.displacements:
                if d.gains:
                    gains = ", ".join(f"{n} +{g:.0%}" for n, g in d.gains)
                    print(f"  {d.month:%Y-%m} {d.node} fell; rose: {gains}")
            for g in gaps:
                print(
                    f"  {g.year} {g.partner}: partner reports ${g.partner_reported:,.0f}, "
                    f"Mexico ${g.mexico_reported:,.0f}"
                )
            for v in uv.outliers[:5]:
                print(
                    f"  {v.period:%Y-%m} {v.partner}: ${v.usd_per_kg:,.2f}/kg "
                    f"({v.kg:,.0f} kg; z {v.z:+.1f}; code median ${uv.median_usd_per_kg:,.2f})"
                )
    print("\nSource: UN Comtrade. Cues to examine, not findings.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
