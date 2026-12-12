"""TCO-side route indicators (PLAN.md Phase 4, decision 21): share of flow per node, change
points and displacement pairs. Local; no API calls.

Each family is a monthly count per node, turned into each node's share of the family total,
so a shift shows as one node's share falling while others rise. Shares, not raw counts: raw
counts track enforcement effort and media attention (CLAUDE.md analytic standards).

Families:
- ``cbp-seizures-ports`` / ``cbp-seizures-between``: CBP drug seizures by field office
  (ports of entry, land only) or Border Patrol sector (between ports), per drug type. Change
  points run on each node's share of seizure *events*; its share of seizure *weight* is
  shown beside it. One large load can dominate a month's weight, so weight shares moved
  about twice as often as event shares on the 2019-2026 data.
- ``cbp-encounters-ports`` / ``cbp-encounters-between``: CBP encounters, the people flow.
- ``attacks-on-security-forces``: ACLED events in Mexico in which an armed group or militia
  attacks state forces, by state. Threat activity at the source's precision; no unit, force
  or response detail is used (hard rule 4).
- ``news-seizures``: news-reported seizures in Mexico, each counted once (ADR 0017), by
  state and drug family. Collection starts 2026-11-11, so it is too short for change points.
- ``news-seizure-methods`` / ``news-seizure-concealment``: the drug and precursor seizures
  among them (firearms, ammunition and cash are mostly found on people at arrests, not moved
  as loads) by the conveyance or concealment the source reports (``extract-v16`` rule S7:
  how traffickers moved and hid the item, never how it was found). Here the nodes are
  methods, so a shift
  shows as one method's share of the stated methods falling while another rises. Groups are
  all of Mexico or one state of the cited corridor graph (``CORRIDOR_STATES``). Seizures that
  state no method are left out of the shares and counted in a coverage notice. Too short for
  change points, like ``news-seizures``.

Change points: optimal partitioning of each node's monthly share into segments of constant
mean (squared-error cost), with a penalty of ``2 * log(n) * sigma^2`` per change, where sigma
is the noise level estimated from month-to-month differences (median absolute deviation).
A change counts only if its segments are at least ``MIN_SEGMENT`` months long and the mean
share moves by at least ``MIN_SHIFT``. Displacement pairs: for each fall, the other nodes
whose mean share over the ``WINDOW`` months after the change rose against the months before.

What the indicators cannot say: why flow moved. Enforcement changes move seizure shares too;
that analysis stays the owner's (decision 21). Nothing here infers where security forces are.

Run: ``uv run python -m app.analytics.routes [--family F] [--group G]``.
"""

from __future__ import annotations

import argparse
import datetime as dt
import itertools
import math
import statistics
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.db.models import BorderMetric, Event, Node, ReferenceArea, Seizure, Source
from app.db.session import session_factory
from app.enrich.seizure_groups import family as seizure_family

MIN_SEGMENT = 6  # months
MIN_SHIFT = 0.05  # five percentage points of share
WINDOW = 6  # months each side of a change, for displacement
MIN_MEAN_SHARE = 0.02  # nodes below this share are shown but not tested for change
NEWS_START = dt.date(2026, 11, 1)  # news collection began 2026-11-11

CBP_NOTICE = (
    "Uses U.S. Customs and Border Protection public data; not endorsed by CBP. Figures are "
    "revised until fiscal-year close. Seizures and encounters reflect enforcement activity as "
    "well as flow: a share can move because enforcement moved."
)
ACLED_NOTICE = (
    "Source: ACLED (Armed Conflict Location & Event Data), acleddata.com. Event-level data "
    "lags about 12 months. Attacks are counted by state only, as threat activity."
)
NEWS_NOTICE = (
    "News-reported seizures, each counted once (ADR 0017). Collection began 2026-11-11, so "
    "the series is too short for change points; counts follow media attention."
)
METHOD_NOTICE = (
    "News-reported drug and precursor seizures, each counted once (ADR 0017), by the method "
    "the source reports: how traffickers moved or hid the load, never how it was found (hard "
    "rule 4). Firearms, ammunition and cash are left out: most are found on people at arrests, "
    "not moved as loads. Collection "
    "began 2026-11-11, so the series is too short for change points; it shows the method mix "
    "and builds history. Media attention and reporting habits shape which methods get named."
)
PORT_NOTICE = (
    "Seizures each counted once (ADR 0017) whose source names a Mexican seaport or airport on "
    "the corridor graph: customs (ANAM) and FGR releases back to 2022, news since 2026-11-11. "
    "It shows where seizures were reported, not how much flow each port carries: releases "
    "cover some ports far more than others. Too sparse for change points. Airports and ports "
    "not on the graph (Tijuana, Cancún) are left out."
)
SHARE_NOTICE = (
    "A change in share shows that flow moved between nodes, not why. Change points are "
    "statistical cues for the analyst, not findings."
)


@dataclass(frozen=True)
class Family:
    slug: str
    label: str
    unit: str
    groups: tuple[str, ...]  # drug types or "all"
    notice: str


CBP_DRUGS = ("Fentanyl", "Methamphetamine", "Cocaine", "Heroin", "Marijuana")
# States of the Mexican nodes in the cited corridor graph (nodes.geojson + edges.yaml): ports
# of Manzanillo and Lazaro Cardenas, Guadalajara airport, the Sinaloa, Jalisco and Michoacan
# lab regions, and the Baja California and Sonora transit hubs. A test keeps this in step.
CORRIDOR_STATES = ("MX-BCN", "MX-COL", "MX-JAL", "MX-MIC", "MX-SIN", "MX-SON")
# Seizure families that are smuggled loads; anything else whose substance names a drug counts.
LOAD_FAMILIES = ("cocaine", "methamphetamine", "fentanyl", "marijuana", "heroin", "precursor",
                 "ketamine")  # fmt: skip
METHOD_FIELDS = {
    "news-seizure-methods": "conveyance",
    "news-seizure-concealment": "concealment",
}
MONEY_FAMILIES = ("cash", "instruments")
# Display names for groups that are neither a drug type nor a state.
GROUP_NAMES = {"drugs": "Drugs and precursors", "money": "Cash and monetary instruments"}
NEWS_DRUGS = ("fentanyl", "methamphetamine", "cocaine", "marijuana", "precursor", "firearms")
FAMILIES = {
    f.slug: f
    for f in (
        Family("cbp-seizures-ports", "CBP drug seizures at ports of entry (land), by field office",
               "seizure events", CBP_DRUGS, CBP_NOTICE),
        Family("cbp-seizures-between", "CBP drug seizures between ports, by Border Patrol sector",
               "seizure events", CBP_DRUGS, CBP_NOTICE),
        Family("cbp-encounters-ports", "CBP encounters at ports of entry, by field office",
               "persons", ("all",), CBP_NOTICE),
        Family("cbp-encounters-between", "CBP encounters between ports, by Border Patrol sector",
               "persons", ("all",), CBP_NOTICE),
        Family("attacks-on-security-forces",
               "Armed-group attacks on state forces in Mexico, by state (ACLED)",
               "events", ("all",), ACLED_NOTICE),
        Family("news-seizures", "News-reported seizures in Mexico, by state",
               "seizures", NEWS_DRUGS, NEWS_NOTICE),
        Family("news-seizures-ports", "Seizures at Mexican seaports and airports, by port",
               "seizures", ("all", "drugs", "money"), PORT_NOTICE),
        Family("news-seizure-methods",
               "News-reported seizures in Mexico, by stated conveyance (all, or a corridor state)",
               "seizures", ("all", *CORRIDOR_STATES), METHOD_NOTICE),
        Family("news-seizure-concealment",
               "News-reported seizures in Mexico, by stated concealment (all, or a corridor state)",
               "seizures", ("all", *CORRIDOR_STATES), METHOD_NOTICE),
    )
}  # fmt: skip
COMPONENTS = {"ports": "Office of Field Operations", "between": "U.S. Border Patrol"}


@dataclass
class Change:
    node: str
    month: dt.date
    before: float
    after: float

    @property
    def delta(self) -> float:
        return self.after - self.before


@dataclass
class Displacement:
    node: str  # the node whose share fell
    month: dt.date
    drop: float
    gains: list[tuple[str, float]]  # (node, rise in share), largest first


@dataclass
class Indicator:
    family: Family
    group: str
    months: list[dt.date]
    totals: list[float]
    shares: dict[str, list[float | None]]  # node -> share per month (None: no flow that month)
    names: dict[str, str]
    weight_shares: dict[str, list[float | None]] = field(default_factory=dict)  # CBP seizures
    changes: list[Change] = field(default_factory=list)
    displacements: list[Displacement] = field(default_factory=list)
    tested: list[str] = field(default_factory=list)
    notices: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- data


Counts = dict[str, dict[dt.date, float]]  # node slug -> month -> value


def cbp_counts(session: Session, metric: str, component: str, drug: str | None) -> Counts:
    """Newest snapshot per (AOR, month, dimension key), summed per AOR and month."""
    latest = (
        select(BorderMetric)
        .where(BorderMetric.metric == metric, BorderMetric.aor_node_id.is_not(None))
        .where(BorderMetric.dimensions["component"].astext == COMPONENTS[component])
        .ext(distinct_on(BorderMetric.aor_node_id, BorderMetric.month, BorderMetric.dimension_key))
        .order_by(
            BorderMetric.aor_node_id,
            BorderMetric.month,
            BorderMetric.dimension_key,
            BorderMetric.snapshot_date.desc(),
        )
    )
    if metric.startswith("seizure"):
        latest = latest.where(BorderMetric.dimensions["land_filter"].astext == "Land Only")
    if drug:
        latest = latest.where(BorderMetric.dimensions["drug_type"].astext == drug)
    sub = latest.subquery()
    rows = session.execute(
        select(Node.slug, sub.c.month, func.sum(sub.c.value))
        .join(Node, Node.id == sub.c.aor_node_id)
        .group_by(Node.slug, sub.c.month)
    ).all()
    out: Counts = defaultdict(dict)
    for slug, month, value in rows:
        out[slug][month] = float(value)
    return dict(out)


def attack_counts(session: Session) -> Counts:
    """ACLED events in Mexico: an armed group or militia against state forces, by state."""
    month = func.date_trunc("month", Event.event_date)
    rows = session.execute(
        select(Event.admin1_code, month, func.count())
        .join(Source, Source.id == Event.source_id)
        .where(Source.slug == "acled", Event.country_iso3 == "MEX")
        .where(Event.admin1_code.is_not(None))
        .where(Event.attributes["inter2"].astext == "State forces")
        .where(Event.attributes["inter1"].astext.in_(("Political militia", "Identity militia")))
        .group_by(Event.admin1_code, month)
    ).all()
    out: Counts = defaultdict(dict)
    for code, m, n in rows:
        out[code][m.date() if isinstance(m, dt.datetime) else m] = float(n)
    return dict(out)


def news_seizure_counts(session: Session, drug: str) -> Counts:
    """Seizures in Mexico counted once (ADR 0017), by state and month, for one drug family."""
    rows = session.execute(
        select(Seizure.admin1_code, Seizure.seizure_date, Seizure.substance)
        .where(Seizure.duplicate_of_id.is_(None), Seizure.country_iso3 == "MEX")
        .where(Seizure.admin1_code.is_not(None), Seizure.seizure_date >= NEWS_START)
    ).all()
    out: Counts = defaultdict(lambda: defaultdict(float))
    for code, day, substance in rows:
        if code and seizure_family(substance) == drug:
            out[code][day.replace(day=1)] += 1.0
    return {k: dict(v) for k, v in out.items()}


def port_seizure_counts(session: Session, group: str) -> Counts:
    """Seizures counted once at Mexican seaports and airports, by node and month: all, drug
    and precursor loads, or cash and monetary instruments."""
    rows = session.execute(
        select(Node.slug, Seizure.seizure_date, Seizure.substance)
        .join(Node, Node.id == Seizure.node_id)
        .where(Seizure.duplicate_of_id.is_(None), Node.node_type.in_(("seaport", "airport")))
        .where(Node.country_iso3 == "MEX")
    ).all()
    out: Counts = defaultdict(lambda: defaultdict(float))
    for slug, day, substance in rows:
        money = seizure_family(substance) in MONEY_FAMILIES
        if (
            group == "all"
            or (group == "money" and money)
            or (group == "drugs" and is_load(substance))
        ):
            out[slug][day.replace(day=1)] += 1.0
    return {k: dict(v) for k, v in out.items()}


def is_load(substance: str) -> bool:
    fam = seizure_family(substance)
    return fam in LOAD_FAMILIES or "drug" in fam.lower()


def method_counts(session: Session, field: str, state: str) -> tuple[Counts, int, int]:
    """Drug and precursor seizures in Mexico counted once, by stated method and month, for all
    of Mexico or one state; also how many such seizures there were and how many stated it."""
    column = getattr(Seizure, field)
    stmt = select(column, Seizure.seizure_date, Seizure.substance).where(
        Seizure.duplicate_of_id.is_(None),
        Seizure.country_iso3 == "MEX",
        Seizure.seizure_date >= NEWS_START,
    )
    if state != "all":
        stmt = stmt.where(Seizure.admin1_code == state)
    out: Counts = defaultdict(lambda: defaultdict(float))
    total = stated = 0
    for method, day, substance in session.execute(stmt):
        if not is_load(substance):
            continue
        total += 1
        if method:
            stated += 1
            out[method][day.replace(day=1)] += 1.0
    return {k: dict(v) for k, v in out.items()}, total, stated


def method_label(slug: str) -> str:
    special = {"go_fast_boat": "Go-fast boat", "air_cargo": "Commercial air cargo",
               "air_passenger": "Commercial air passenger"}  # fmt: skip
    return special.get(slug) or slug.replace("_", " ").capitalize()


def counts_for(session: Session, family: str, group: str) -> Counts:
    drug = None if group == "all" else group
    if family.startswith("cbp-seizures-"):
        return cbp_counts(session, "seizure_events", family.rsplit("-", 1)[1], drug)
    if family.startswith("cbp-encounters-"):
        return cbp_counts(session, "encounters", family.rsplit("-", 1)[1], None)
    if family == "attacks-on-security-forces":
        return attack_counts(session)
    if family == "news-seizures":
        return news_seizure_counts(session, group)
    if family == "news-seizures-ports":
        return port_seizure_counts(session, group)
    if family in METHOD_FIELDS:
        return method_counts(session, METHOD_FIELDS[family], group)[0]
    raise KeyError(family)


# --------------------------------------------------------------------------- shares


def to_shares(
    counts: Counts,
) -> tuple[list[dt.date], list[float], dict[str, list[float | None]]]:
    """A continuous month index, totals per month, and each node's share per month."""
    present = {m for series in counts.values() for m in series}
    if not present:
        return [], [], {}
    months: list[dt.date] = []
    m = min(present)
    while m <= max(present):
        months.append(m)
        m = (m.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    totals = [sum(series.get(mm, 0.0) for series in counts.values()) for mm in months]
    pairs = list(zip(months, totals, strict=True))
    shares: dict[str, list[float | None]] = {
        node: [series.get(mm, 0.0) / t if t > 0 else None for mm, t in pairs]
        for node, series in counts.items()
    }
    return months, totals, shares


# --------------------------------------------------------------------------- change points


def noise(values: list[float]) -> float:
    """Noise level from month-to-month differences (median absolute deviation, scaled)."""
    diffs = [b - a for a, b in itertools.pairwise(values)]
    if len(diffs) < 2:
        return 0.0
    med = statistics.median(diffs)
    mad = statistics.median(abs(d - med) for d in diffs)
    return 1.4826 * mad / math.sqrt(2)


def segments(values: list[float], *, min_size: int = MIN_SEGMENT) -> list[int]:
    """Start indexes of optimal constant-mean segments (always includes 0)."""
    n = len(values)
    if n < 2 * min_size:
        return [0]
    sigma = noise(values)
    if sigma == 0:
        sigma = statistics.pstdev(values) or 1e-9
    penalty = 2 * math.log(n) * sigma**2
    csum = [0.0]
    csq = [0.0]
    for v in values:
        csum.append(csum[-1] + v)
        csq.append(csq[-1] + v * v)

    def cost(i: int, j: int) -> float:  # squared error of values[i:j] about their mean
        s, q, k = csum[j] - csum[i], csq[j] - csq[i], j - i
        return q - s * s / k

    best = [0.0] + [math.inf] * n
    prev = [0] * (n + 1)
    for j in range(min_size, n + 1):
        for i in [0, *range(min_size, j - min_size + 1)]:
            if best[i] == math.inf:
                continue
            c = best[i] + cost(i, j) + (penalty if i > 0 else 0.0)
            if c < best[j]:
                best[j], prev[j] = c, i
    starts: list[int] = []
    j = n
    while j > 0:
        starts.append(prev[j])
        j = prev[j]
    return sorted(set(starts))


def changes_for(
    node: str,
    months: list[dt.date],
    share: list[float | None],
    *,
    min_size: int = MIN_SEGMENT,
    min_shift: float = MIN_SHIFT,
) -> list[Change]:
    # Months with no data at all (share None) are left out, not read as a zero share: a gap
    # in a snapshot is not a node losing its flow.
    observed = [(m, s) for m, s in zip(months, share, strict=True) if s is not None]
    when = [m for m, _ in observed]
    values = [s for _, s in observed]
    starts = segments(values, min_size=min_size)
    bounds = [*starts, len(values)]
    found: list[Change] = []
    for k in range(1, len(starts)):
        before = values[bounds[k - 1] : bounds[k]]
        after = values[bounds[k] : bounds[k + 1]]
        change = Change(node, when[bounds[k]], statistics.fmean(before), statistics.fmean(after))
        if abs(change.delta) >= min_shift:
            found.append(change)
    return found


def displacement(
    change: Change,
    months: list[dt.date],
    shares: dict[str, list[float | None]],
    *,
    window: int = WINDOW,
) -> Displacement:
    t = months.index(change.month)
    gains: list[tuple[str, float]] = []
    for node, share in shares.items():
        if node == change.node:
            continue
        before = [s for s in share[max(0, t - window) : t] if s is not None]
        after = [s for s in share[t : t + window] if s is not None]
        if not before or not after:
            continue
        rise = statistics.fmean(after) - statistics.fmean(before)
        if rise >= max(0.02, 0.25 * -change.delta):
            gains.append((node, rise))
    gains.sort(key=lambda g: -g[1])
    return Displacement(change.node, change.month, change.delta, gains)


# --------------------------------------------------------------------------- assembly


def names(session: Session, keys: Iterable[str]) -> dict[str, str]:
    """Display names: node slugs (CBP areas) or admin1 codes (Mexican states)."""
    wanted = list(keys)
    found = {
        k: v for k, v in session.execute(select(Node.slug, Node.name).where(Node.slug.in_(wanted)))
    }
    states = session.execute(
        select(ReferenceArea.admin1_code, ReferenceArea.name).where(
            ReferenceArea.area_type == "admin1", ReferenceArea.admin1_code.in_(wanted)
        )
    )
    found |= {code: name for code, name in states if code}
    return {k: found.get(k, k) for k in wanted}


def indicator(session: Session, family: str, group: str) -> Indicator:
    fam = FAMILIES[family]
    if group not in fam.groups:
        raise KeyError(group)
    months, totals, shares = to_shares(counts_for(session, family, group))
    if family in METHOD_FIELDS:
        _, total, stated = method_counts(session, METHOD_FIELDS[family], group)
        where = "Mexico" if group == "all" else names(session, [group])[group]
        coverage = (
            f"{stated} of {total} drug and precursor seizures in {where} since "
            f"{NEWS_START:%Y-%m-%d} "
            f"({stated / total:.0%}) state a {METHOD_FIELDS[family]}; the shares cover only those."
            if total
            else f"No drug or precursor seizures in {where} since {NEWS_START:%Y-%m-%d}."
        )
        ind = Indicator(fam, group, months, totals, shares, {m: method_label(m) for m in shares})
        ind.notices = [fam.notice, coverage, SHARE_NOTICE]
        return ind  # too short for change points
    ind = Indicator(fam, group, months, totals, shares, names(session, shares))
    ind.notices = [fam.notice, SHARE_NOTICE]
    if family.startswith("cbp-seizures-"):
        weight = cbp_counts(session, "seizure_lbs", family.rsplit("-", 1)[1], group)
        w_months, _, w_shares = to_shares(weight)
        index = {m: i for i, m in enumerate(w_months)}
        ind.weight_shares = {
            node: [w_shares.get(node, [])[index[m]] if m in index and node in w_shares else None
                   for m in months]
            for node in shares
        }  # fmt: skip
    if family in ("news-seizures", "news-seizures-ports"):
        return ind  # too short or too sparse for change points
    for node, share in shares.items():
        observed = [s for s in share if s is not None]
        if not observed or statistics.fmean(observed) < MIN_MEAN_SHARE:
            continue
        ind.tested.append(node)
        ind.changes += changes_for(node, months, share)
    ind.changes.sort(key=lambda c: (c.month, c.node))
    ind.displacements = [
        displacement(c, months, shares) for c in ind.changes if c.delta <= -MIN_SHIFT
    ]
    return ind


def summary(ind: Indicator) -> dict[str, Any]:
    return {
        "family": ind.family.slug,
        "group": ind.group,
        "months": len(ind.months),
        "nodes": len(ind.shares),
        "tested": len(ind.tested),
        "changes": len(ind.changes),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.analytics.routes")
    parser.add_argument("--family", choices=sorted(FAMILIES))
    parser.add_argument("--group", help="drug type, or 'all'")
    args = parser.parse_args(argv)
    families = [args.family] if args.family else sorted(FAMILIES)
    with session_factory()() as session:
        for fam in families:
            groups = [args.group] if args.group else list(FAMILIES[fam].groups)
            for group in groups:
                ind = indicator(session, fam, group)
                span = f"{ind.months[0]:%Y-%m}..{ind.months[-1]:%Y-%m}" if ind.months else "-"
                if fam in METHOD_FIELDS:  # mix over the whole span, and coverage
                    print(f"\n{fam} [{group}] {span}: {ind.notices[1]}")
                    total = sum(ind.totals)
                    mix = {n: sum(s * t for s, t in zip(v, ind.totals, strict=True) if s)
                           for n, v in ind.shares.items()}  # fmt: skip
                    for n, k in sorted(mix.items(), key=lambda kv: -kv[1]):
                        print(f"  {ind.names[n]:<24} {k:4.0f}  {k / total:6.1%}")
                    continue
                print(f"\n{fam} [{group}] {span}: {len(ind.tested)} nodes tested, "
                      f"{len(ind.changes)} changes")  # fmt: skip
                for c in ind.changes:
                    print(f"  {c.month:%Y-%m} {ind.names[c.node]:<32} "
                          f"{c.before:6.1%} -> {c.after:6.1%} ({c.delta:+.1%})")  # fmt: skip
                for d in ind.displacements:
                    gains = ", ".join(f"{ind.names[n]} {g:+.1%}" for n, g in d.gains[:3])
                    print(f"    fall at {ind.names[d.node]} {d.month:%Y-%m}: "
                          f"rises at {gains or 'none above threshold'}")  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
