"""ATF firearms trace data for Mexico, imported from the owner's saved copy of the report page.

atf.gov refuses automated fetches (HTTP 403), so the owner saves the HTML report and this
module imports it (ADR 0019 part 4, amendment 1):

    make ingest SOURCE=atf FILE="data/raw/atf/manual/<saved report page>.html"

Rules:
- Only two of the report's three tables are stored: firearms by source category, and by
  firearm type. The table of U.S.-sourced firearms by trace outcome measures ATF's tracing,
  an enforcement capability, so it is skipped (hard rule 4).
- Subtotals are checked against their rows, and both tables against the same yearly total;
  a mismatch means the layout changed and nothing is stored.
- Each edition is kept under its "as of" query date. Later editions revise earlier years
  (recoveries are filed by year of recovery), so rows are never overwritten across editions.
- Mexico only. The Central America and Caribbean reports are outside the current AOI.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

from lxml import html as lxml_html
from sqlalchemy import Boolean, literal_column
from sqlalchemy.dialects.postgresql import insert

from app.db.models import FirearmTrace
from app.db.session import session_factory
from app.ingest.raw import sha256_bytes
from app.ingest.runs import file_already_ingested, ingest_run, source_id

log = logging.getLogger(__name__)

SOURCE = "atf"
JOB = "atf"
COUNTRY = "MX"

# Row labels as ATF prints them -> stored category. Subtotal rows are checked, not stored.
SOURCE_ROWS = {
    "Manufactured in the United States": "us_manufactured",
    "Imported into the United States": "us_imported",
    "Non-U.S. Manufacturer": "non_us_manufacturer",
    "Undetermined Country of Origin": "undetermined_origin",
}
TYPE_ROWS = {
    "Pistols": "pistol",
    "Revolvers": "revolver",
    "Rifles": "rifle",
    "Shotguns": "shotgun",
    "Other": "other",
}
US_SOURCED = ("us_manufactured", "us_imported")
UNDETERMINED = ("non_us_manufacturer", "undetermined_origin")

# Table captions (the heading just before each table), matched case-insensitively.
_CAPTIONS = {
    "source": re.compile(r"^firearms recovered in mexico\s*and submitted", re.IGNORECASE),
    "outcome": re.compile(r"^u\.s\. sourced firearms recovered in mexico", re.IGNORECASE),
    "type": re.compile(r"^types of firearms recovered in mexico", re.IGNORECASE),
}
_AS_OF = re.compile(r"\(as of ([A-Z][a-z]+ \d{1,2}, \d{4})\)")
_YEAR = re.compile(r"CY\s*(\d{4})")
_DASH = "[-\u2013]"  # hyphen or en dash
_TITLE = re.compile(rf"Firearms Trace Data:\s*Mexico\s*{_DASH}\s*(\d{{4}})\s*{_DASH}\s*(\d{{4}})")


class AtfFormatError(ValueError):
    """The page does not have the expected ATF Mexico trace layout."""


@dataclass
class Edition:
    title: str
    as_of: dt.date
    url: str | None
    years: list[int]
    # (table, category, year) -> traces
    counts: dict[tuple[str, str, int], int] = field(default_factory=dict)


def _text(el: lxml_html.HtmlElement) -> str:
    return " ".join(el.text_content().split())


def _int(cell: str) -> int:
    digits = cell.replace(",", "").strip()
    if not digits.isdigit():
        raise AtfFormatError(f"expected a count, found {cell!r}")
    return int(digits)


def _caption(table: lxml_html.HtmlElement) -> str | None:
    """Name of the table from the nearest preceding h4 heading."""
    for el in table.itersiblings(preceding=True):
        if el.tag == "h4":
            text = _text(el)
            for name, pattern in _CAPTIONS.items():
                if pattern.search(text):
                    return name
            return None
    return None


def _years(table: lxml_html.HtmlElement) -> list[int]:
    first = table.xpath(".//tr[1]")[0]
    return [int(y) for y in _YEAR.findall(_text(first))]


def _rows(table: lxml_html.HtmlElement, years: list[int]) -> dict[str, list[int]]:
    """Row label -> counts per year (the '#' columns; the '%' columns are ignored).

    Repeated "Subtotal" rows are numbered in print order ("Subtotal 1", "Subtotal 2").
    """
    out: dict[str, list[int]] = {}
    subtotals = 0
    for tr in table.xpath(".//tr"):
        cells = tr.xpath("./th|./td")
        if len(cells) != 1 + 2 * len(years):
            continue  # the year row and section headings
        label = _text(cells[0])
        counts = [_text(c) for c in cells[1::2]]
        if not label:
            continue  # the "# of Traces / %" row
        if label == "Subtotal":
            subtotals += 1
            label = f"Subtotal {subtotals}"
        if label in out:
            raise AtfFormatError(f"row {label!r} appears twice")
        out[label] = [_int(c) for c in counts]
    return out


def _table(rows: dict[str, list[int]], labels: dict[str, str], name: str) -> dict[str, list[int]]:
    missing = set(labels) - set(rows)
    if missing:
        raise AtfFormatError(f"{name} table is missing rows {sorted(missing)}")
    if "Total" not in rows:
        raise AtfFormatError(f"{name} table has no Total row")
    out = {cat: rows[label] for label, cat in labels.items()}
    out["total"] = rows["Total"]
    return out


def _check(counts: dict[str, list[int]], years: list[int], name: str) -> None:
    for i, year in enumerate(years):
        parts = sum(v[i] for k, v in counts.items() if k != "total")
        if parts != counts["total"][i]:
            raise AtfFormatError(
                f"{name} rows for {year} sum to {parts}, not the total {counts['total'][i]}"
            )


def parse(content: bytes) -> Edition:
    doc = lxml_html.fromstring(content.decode("utf-8", errors="replace"))
    page = _text(doc)
    title_match = _TITLE.search(page)
    if title_match is None:
        raise AtfFormatError("not an ATF 'Firearms Trace Data: Mexico' report")
    as_of_match = _AS_OF.search(page)
    if as_of_match is None:
        raise AtfFormatError("no '(as of ...)' query date on the page")
    as_of = dt.datetime.strptime(as_of_match.group(1), "%B %d, %Y").replace(tzinfo=dt.UTC).date()
    canonical = doc.xpath("//link[@rel='canonical']/@href")
    tables = {name: t for t in doc.xpath("//table") if (name := _caption(t))}
    for name in ("source", "type"):
        if name not in tables:
            raise AtfFormatError(f"no {name} table found")
    years = _years(tables["source"])
    if not years or _years(tables["type"]) != years:
        raise AtfFormatError(f"year columns differ or are missing: {years}")

    source_rows = _rows(tables["source"], years)
    source = _table(source_rows, SOURCE_ROWS, "source")
    _check(source, years, "source")
    for label, parts in (("Subtotal 1", US_SOURCED), ("Subtotal 2", UNDETERMINED)):
        printed = source_rows.get(label)  # ATF's own subtotals, in print order
        if printed != [sum(source[c][i] for c in parts) for i in range(len(years))]:
            raise AtfFormatError(f"source table {label} does not match its rows")
    kinds = _table(_rows(tables["type"], years), TYPE_ROWS, "type")
    _check(kinds, years, "type")
    if kinds["total"] != source["total"]:
        raise AtfFormatError("type and source tables have different yearly totals")

    edition = Edition(
        title=f"Firearms Trace Data: Mexico - {title_match.group(1)}-{title_match.group(2)}",
        as_of=as_of,
        url=str(canonical[0]) if canonical else None,
        years=years,
    )
    for table_name, counts in (("source", source), ("type", kinds)):
        for category, values in counts.items():
            for year, value in zip(years, values, strict=True):
                edition.counts[(table_name, category, year)] = value
    return edition


def run_file(path: Path) -> int:
    content = path.read_bytes()
    sha = sha256_bytes(content)
    with ingest_run(JOB, source_slug=SOURCE, params={"file": path.name}) as run:
        if file_already_ingested(JOB, sha):
            log.info("unchanged, skipping %s", path.name)
            return 0
        edition = parse(content)
        now = dt.datetime.now(dt.UTC)
        with session_factory()() as session, session.begin():
            sid = source_id(session, SOURCE)
            rows = [
                {
                    "source_id": sid,
                    "source_url": edition.url or f"file://{path.name}",
                    "retrieved_at": now,
                    "as_of": edition.as_of,
                    "report_title": edition.title,
                    "recovery_country": COUNTRY,
                    "table_name": table_name,
                    "category": category,
                    "year": year,
                    "traces": traces,
                }
                for (table_name, category, year), traces in edition.counts.items()
            ]
            base = insert(FirearmTrace).values(rows)
            stmt = base.on_conflict_do_update(
                constraint="uq_firearm_traces_edition",
                set_={"traces": base.excluded.traces, "retrieved_at": base.excluded.retrieved_at},
            ).returning(literal_column("(xmax = 0)", Boolean))
            for (was_insert,) in session.execute(stmt):
                run.inserted += int(was_insert)
                run.updated += int(not was_insert)
        run.params |= {
            "files": [{"sha256": sha, "file": path.name}],
            "as_of": edition.as_of.isoformat(),
            "years": edition.years,
            "rows": len(rows),
        }
        log.info(
            "ATF %s (as of %s): %d rows, %d-%d",
            edition.title, edition.as_of, len(rows), edition.years[0], edition.years[-1],
        )  # fmt: skip
    return 0
