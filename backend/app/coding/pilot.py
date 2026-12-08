"""Blind pilot export for the drone coding scheme (ADR 0016 §5, step 1).

Draws a small stratified sample of drone records, registers it (``coding_samples``) so later
draws exclude it, and writes a coding packet to ``data/raw/coding/<name>/``:

- ``pilot_coding.xlsx``: one row per record, the source's own text, blank coding columns with
  dropdowns for the ADR 0016 fields, and a rules log;
- ``pilot_texts.md``: the same texts as a reading packet;
- ``codebook.md``: the draft scheme's values and rules;
- ``key.json``: pilot IDs to record IDs, the seed, the scheme version and the strata. Keep it
  closed while coding.

**Blind.** The coder sees the date, place, source, URL, language and the source's own words
(ACLED's note, or the outlet's title, teaser and article). Every model code and the
model-written event summary are left out. ACLED records show no ACLED key, so the record can't
be looked up in the dashboard while coding.

The packet holds ACLED text: it stays in ``data/raw/`` (gitignored) and is never committed or
shared (ADR 0006).

    python -m app.coding.pilot                     # 20 records, a fresh random seed
    python -m app.coding.pilot --n 20 --seed 12345 --name pilot-20261129
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import random
import secrets
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.worksheet import Worksheet
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.coding import scheme
from app.core.config import get_settings
from app.db.models import CodingSample, Document, Event, Source, event_documents
from app.db.session import session_factory

NEWS_SHARE = 0.4  # news records are few (about 10% of drone records): oversample them
STATE_GROUPS = {"MX-MIC": "Michoacán", "MX-SIN": "Sinaloa", "MX-GRO": "Guerrero"}
CELL_LIMIT = 32_000  # Excel holds 32,767 characters per cell
META = (
    ("pilot_id", "Pilot ID", 9),
    ("date", "Date", 11),
    ("place", "Place", 24),
    ("source", "Source", 22),
    ("url", "URL", 30),
    ("language", "Lang", 6),
    ("which", "Which record", 28),
    ("text", "Source text", 90),
)


class SampleError(RuntimeError):
    """The draw can't be made (a duplicate name or seed, or too few records)."""


@dataclass
class Candidate:
    event_id: int
    corpus: str  # "acled" or "news"
    state_group: str
    activity: str  # the model's code: used only to spread the draw, never shown


@dataclass
class PilotRecord:
    pilot_id: str
    event_id: int
    corpus: str
    date: dt.date
    place: str
    source: str
    url: str
    language: str
    which: str
    text: str
    document_ids: list[int] = field(default_factory=list)


# --------------------------------------------------------------------------- draw


def used_event_ids(session: Session) -> set[int]:
    """Records already in any coding sample."""
    return {i for ids in session.scalars(select(CodingSample.event_ids)) for i in ids}


def candidates(session: Session) -> list[Candidate]:
    used = used_event_ids(session)
    with_docs = set(session.scalars(select(event_documents.c.event_id).distinct()))
    rows = session.execute(
        select(Event.id, Event.admin1_code, Event.uxs_activity)
        .where(Event.uxs_activity.is_not(None), Event.in_aoi.is_(True))
        .order_by(Event.id)
    )
    return [
        Candidate(
            event_id=eid,
            corpus="news" if eid in with_docs else "acled",
            state_group=STATE_GROUPS.get(code or "", "other"),
            activity=activity or "",
        )
        for eid, code, activity in rows
        if eid not in used
    ]


def _spread(items: list[Candidate], k: int, rng: random.Random) -> list[Candidate]:
    """Take ``k`` items round-robin across (state group, activity) buckets, in random order."""
    buckets: dict[tuple[str, str], list[Candidate]] = defaultdict(list)
    for c in items:
        buckets[(c.state_group, c.activity)].append(c)
    keys = sorted(buckets)
    rng.shuffle(keys)
    for key in keys:
        rng.shuffle(buckets[key])
    out: list[Candidate] = []
    while len(out) < k and any(buckets[key] for key in keys):
        for key in keys:
            if buckets[key] and len(out) < k:
                out.append(buckets[key].pop())
    return out


def draw(pool: list[Candidate], n: int, seed: int) -> list[Candidate]:
    rng = random.Random(seed)  # noqa: S311 - a reproducible sample, not security
    news = [c for c in pool if c.corpus == "news"]
    acled = [c for c in pool if c.corpus == "acled"]
    n_news = min(len(news), max(1, round(n * NEWS_SHARE)))
    picked = _spread(news, n_news, rng)
    picked += _spread(acled, n - len(picked), rng)
    if len(picked) < n:  # not enough ACLED records: top up with news
        rest = [c for c in news if c not in picked]
        picked += _spread(rest, n - len(picked), rng)
    if len(picked) < n:
        raise SampleError(f"only {len(picked)} unused drone records; asked for {n}")
    rng.shuffle(picked)
    return picked


# --------------------------------------------------------------------------- record text


def _place(ev: Event) -> str:
    return ", ".join(p for p in (ev.location_name, ev.admin2_name, ev.admin1_name) if p) or "—"


def build_records(session: Session, picked: list[Candidate]) -> list[PilotRecord]:
    """The source's own words for each picked record, with the metadata a coder needs."""
    out: list[PilotRecord] = []
    for i, cand in enumerate(picked, start=1):
        ev = session.get_one(Event, cand.event_id)
        pilot_id = f"P{i:02d}"
        if cand.corpus == "acled":
            cited = str((ev.attributes or {}).get("source") or "").strip()
            out.append(
                PilotRecord(
                    pilot_id=pilot_id,
                    event_id=ev.id,
                    corpus="acled",
                    date=ev.event_date,
                    place=_place(ev),
                    source=f"ACLED (citing: {cited or 'no outlet named'})",
                    url="",
                    language="en",
                    which="The whole note is one record.",
                    text=ev.description or "",
                )
            )
            continue
        docs = list(
            session.execute(
                select(Document, Source.name)
                .join(event_documents, event_documents.c.document_id == Document.id)
                .join(Source, Source.id == Document.source_id)
                .where(event_documents.c.event_id == ev.id)
                .order_by(Document.id)
            )
        )
        siblings = session.scalar(
            select(func.count(func.distinct(event_documents.c.event_id))).where(
                event_documents.c.document_id.in_([d.id for d, _ in docs])
            )
        )
        where = f"dated {ev.event_date.isoformat()} at {_place(ev)}"
        which = (
            f"The document reports one record, {where}."
            if (siblings or 0) <= 1
            else f"The document reports {siblings} records: code the one {where}."
        )
        parts = []
        for doc, _ in docs:
            body = "\n\n".join(p for p in (doc.title, doc.summary, doc.original_text) if p)
            parts.append(body)
        out.append(
            PilotRecord(
                pilot_id=pilot_id,
                event_id=ev.id,
                corpus="news",
                date=ev.event_date,
                place=_place(ev),
                source="; ".join(sorted({name for _, name in docs})),
                url=" ".join(d.source_url or "" for d, _ in docs).strip(),
                language=",".join(sorted({d.language or "?" for d, _ in docs})),
                which=which,
                text="\n\n---\n\n".join(parts),
                document_ids=[d.id for d, _ in docs],
            )
        )
    return out


# --------------------------------------------------------------------------- packet


def _columns() -> list[tuple[str, str, tuple[str, ...] | None]]:
    cols: list[tuple[str, str, tuple[str, ...] | None]] = [
        (f.name, f.label, f.values) for f in scheme.FIELDS
    ]
    cols += [(name, f"F8 {label}", ("yes",)) for name, label in scheme.CARRIERS]
    cols += [
        (name, label, ("yes", "no") if name == "claim_noted" else None)
        for name, label in scheme.NOTE_COLUMNS
    ]
    return cols


BOLD = Font(bold=True)
HEADER_FILL = PatternFill("solid", fgColor="DDE7F0")
TOP_WRAP = Alignment(wrap_text=True, vertical="top")


def _add_dropdowns(
    ws: Worksheet,
    values: Worksheet,
    coding: list[tuple[str, str, tuple[str, ...] | None]],
    last_row: int,
) -> None:
    """One list dropdown per enumerated coding column, read from the Values sheet."""
    vcol = 0
    for offset, (name, label, options) in enumerate(coding, start=len(META) + 1):
        if not options:
            continue
        vcol += 1
        letter = get_column_letter(vcol)
        values.cell(row=1, column=vcol, value=name).font = BOLD
        for j, option in enumerate(options, start=2):
            values.cell(row=j, column=vcol, value=option)
        dv = DataValidation(
            type="list",
            formula1=f"=Values!${letter}$2:${letter}${len(options) + 1}",
            allow_blank=True,
            showErrorMessage=True,
            errorTitle=label,
            error="Pick a value from the list (or leave it blank).",
        )
        ws.add_data_validation(dv)
        target = get_column_letter(offset)
        dv.add(f"{target}2:{target}{last_row}")


def _rules_sheet(rules: Worksheet) -> None:
    rules.append(["Rule ID", "Field", "Situation", "Rule", "Example pilot ID", "Date"])
    for cell in rules[1]:
        cell.font, cell.fill = BOLD, HEADER_FILL
    for i, width in enumerate((9, 20, 50, 60, 14, 12), start=1):
        rules.column_dimensions[get_column_letter(i)].width = width


def write_workbook(path: Path, records: list[PilotRecord]) -> None:
    wb = Workbook()
    ws = wb.active
    if ws is None:  # a new Workbook always has one sheet
        raise RuntimeError("openpyxl returned no active sheet")
    ws.title = "Coding"
    coding = _columns()
    header = [label for _, label, _ in META] + [label for _, label, _ in coding]
    ws.append(header)
    for cell in ws[1]:
        cell.font, cell.fill, cell.alignment = BOLD, HEADER_FILL, TOP_WRAP
    for r in records:
        text = r.text
        if len(text) > CELL_LIMIT:
            text = text[:CELL_LIMIT] + "\n[truncated: full text in pilot_texts.md]"
        ws.append(
            [r.pilot_id, r.date.isoformat(), r.place, r.source, r.url, r.language, r.which, text]
            + [None] * len(coding)
        )
    for i in range(1, len(header) + 1):
        width = META[i - 1][2] if i <= len(META) else 18
        ws.column_dimensions[get_column_letter(i)].width = width
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = TOP_WRAP
    ws.freeze_panes = "B2"
    _add_dropdowns(ws, wb.create_sheet("Values"), coding, len(records) + 1)
    _rules_sheet(wb.create_sheet("Rules log"))
    wb.save(path)


def write_texts(path: Path, records: list[PilotRecord], name: str) -> None:
    lines = [
        f"# Reading packet: {name}",
        "",
        f"Scheme: {scheme.VERSION}. Blind: no model codes. Code in pilot_coding.xlsx.",
        "",
    ]
    for r in records:
        lines += [
            f"## {r.pilot_id}",
            "",
            f"- **Date:** {r.date.isoformat()} · **Place:** {r.place}",
            f"- **Source:** {r.source}" + (f" · {r.url}" if r.url else ""),
            f"- **Language:** {r.language} · **Which record:** {r.which}",
            "",
            r.text or "(no text stored)",
            "",
        ]
    path.write_text("\n".join(lines), encoding="utf-8")


def write_codebook(path: Path) -> None:
    lines = [
        f"# Codebook: {scheme.VERSION}",
        "",
        "Owner judgment (CLAUDE.md rule 2). Draft for the pilot; log every ambiguity as a "
        "rule in the workbook's Rules log sheet.",
        "",
        "## Principles",
        "",
    ]
    lines += [f"- {p}" for p in scheme.PRINCIPLES]
    lines += [
        "- Don't look records up in the dashboard while coding: it shows the model's codes.",
        "",
        "## Fields",
        "",
    ]
    for f in scheme.FIELDS:
        lines.append(f"### {f.label} (`{f.name}`)")
        lines.append("")
        if f.values:
            lines.append("Values: " + " · ".join(f.values))
            lines.append("")
        lines += [f.rule, ""]
    lines += ["### F8 Carrier evidence (one yes/blank column each)", ""]
    lines += [f"- `{name}`: {label}" for name, label in scheme.CARRIERS]
    lines += [
        "",
        scheme.CARRIER_RULE,
        "",
        "## Claims",
        "",
        "If the text alleges how capability spreads (foreign training, veterans, supply "
        "chains, alliances, online learning), mark `claim_noted` and summarize it in one "
        "sentence. Name the claimant by role or institution, never as a person.",
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")


def write_key(
    path: Path, name: str, seed: int, picked: list[Candidate], records: list[PilotRecord]
) -> dict[str, Any]:
    strata: dict[str, int] = defaultdict(int)
    for c in picked:
        strata[f"{c.corpus}/{c.state_group}/{c.activity}"] += 1
    key = {
        "name": name,
        "purpose": "pilot",
        "scheme_version": scheme.VERSION,
        "seed": seed,
        "created_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "strata": dict(sorted(strata.items())),
        "records": [
            {
                "pilot_id": r.pilot_id,
                "event_id": r.event_id,
                "corpus": r.corpus,
                "document_ids": r.document_ids,
            }
            for r in records
        ],
    }
    path.write_text(json.dumps(key, indent=2, ensure_ascii=False), encoding="utf-8")
    return key


# --------------------------------------------------------------------------- run


def export_pilot(
    session: Session, *, n: int = 20, seed: int | None = None, name: str | None = None
) -> Path:
    """Draw, register and write one pilot packet. Returns its directory."""
    name = name or f"pilot-{dt.datetime.now(dt.UTC):%Y%m%d}"
    if session.scalar(select(CodingSample.id).where(CodingSample.name == name)):
        raise SampleError(f"a coding sample named {name!r} already exists")
    if seed is None:
        seed = secrets.randbits(31)
    if session.scalar(select(CodingSample.id).where(CodingSample.seed == seed)):
        raise SampleError(f"seed {seed} was already used; pilot and validation draws differ")
    picked = draw(candidates(session), n, seed)
    records = build_records(session, picked)
    out = get_settings().raw_dir / "coding" / name
    out.mkdir(parents=True, exist_ok=False)
    write_workbook(out / "pilot_coding.xlsx", records)
    write_texts(out / "pilot_texts.md", records, name)
    write_codebook(out / "codebook.md")
    key = write_key(out / "key.json", name, seed, picked, records)
    session.add(
        CodingSample(
            name=name,
            purpose="pilot",
            scheme_version=scheme.VERSION,
            seed=seed,
            event_ids=[r.event_id for r in records],
            strata=key["strata"],
            output_dir=str(out),
        )
    )
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.coding.pilot", description=__doc__)
    parser.add_argument("--n", type=int, default=20, help="records to draw (default 20)")
    parser.add_argument("--seed", type=int, help="random seed (default: a fresh one)")
    parser.add_argument("--name", help="sample name (default pilot-YYYYMMDD)")
    args = parser.parse_args(argv)
    with session_factory()() as session, session.begin():
        out = export_pilot(session, n=args.n, seed=args.seed, name=args.name)
    print(f"pilot packet written to {out}")
    print("open pilot_coding.xlsx and codebook.md; keep key.json closed while coding")
    return 0


if __name__ == "__main__":
    sys.exit(main())
