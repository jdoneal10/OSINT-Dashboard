"""Strategic-competition sites: the owner's PiX export of Chinese, Russian and Iranian sites and
projects in Mexico and Central America (ADR 0011).

A context layer, not a tracked actor set: port terminals run by state-linked operators,
commercial drone retail and distribution, embassies, trade offices and the like, joined to the
route and unmanned-systems views. No alerts, scoring or INTSUM sections about state actors.

    make ingest SOURCE=strategic FILE="~/Desktop/OSINT Files/StrategicCompetition_20261114.xlsx"

- **Rule 1:** a cell carrying a control marking (FOUO, CUI, NOFORN, LES and the like) stops the
  import before anything is stored: such a file is not open-source and needs the owner.
- **Rule 4:** a site in a partner country whose name shows a government security, police or
  surveillance facility (a police academy, a "Safe City" camera network, a police drone unit)
  is dropped and counted in the run. Foreign-state and company sites (Russian installations,
  Chinese security firms, overseas police stations) stay. Nicaragua is not treated as a
  partner (ADR 0011; the owner may override).
- **Rule 2:** every row keeps every source the compilation cites (title and URL).
- A new full file replaces the layer: sites missing from it are deleted. The raw file is kept
  in ``data/raw/strategic/`` and never committed (the PiX permission does not allow
  redistribution).
"""

from __future__ import annotations

import datetime as dt
import io
import logging
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert

from app.db.models import StrategicSite
from app.db.session import session_factory
from app.ingest.raw import sha256_bytes, write_raw
from app.ingest.runs import file_already_ingested, ingest_run, source_id

log = logging.getLogger(__name__)

SOURCE = "pix-strategic"
JOB = "strategic"
REQUIRED = (
    "Object_ID", "Site_Name", "Alt_Name", "Actor_Name", "Actor_Nation", "Actor_Type", "Category",
    "Subcategory_1", "Subcategory_2", "Status", "Last_Date_Updated", "Country_Territory",
    "Admin_1", "City_Village", "Location_Precision", "Lat", "Lon", "Description", "Source_1",
    "Source_1_URL",
)  # fmt: skip
DATE_COLUMNS = {"announced": "Date_Announced", "contract_signed": "Date_Contract_Signed",
                "begun": "Date_Begun", "completed": "Date_Completed"}  # fmt: skip
COUNTRIES = {
    "Mexico": "MEX", "Guatemala": "GTM", "Belize": "BLZ", "Honduras": "HND", "El Salvador": "SLV",
    "Nicaragua": "NIC", "Costa Rica": "CRI", "Panama": "PAN",
}  # fmt: skip
# Partner governments whose security sites are never stored (hard rule 4). Nicaragua is not one
# (ADR 0011): Russian military installations there are foreign-state activity.
PARTNERS = {"MEX", "GTM", "BLZ", "HND", "SLV", "CRI", "PAN"}
SECURITY_SITE = re.compile(
    r"\b(police|polic[ií]a|safe city|ciudad segura|C[45]i?|security secretariat|"
    r"secretariat of (?:public|citizen|civil|civilian) (?:security|protection)|"
    r"secretar[ií]a de seguridad|seguridad (?:p[uú]blica|ciudadana)|guardia nacional|"
    r"national guard|sedena|semar|ej[eé]rcito|army|navy|armada|naval base|air force|"
    r"fuerza a[eé]rea|aduanas?|customs)\b",
    re.IGNORECASE,
)
# Control markings, matched case-sensitively as written on marked material (hard rule 1).
MARKINGS = re.compile(
    r"\b(?:FOUO|CUI|NOFORN|LES|LIMDIS|ORCON|REL TO|FOR OFFICIAL USE ONLY|"
    r"LAW ENFORCEMENT SENSITIVE|CONTROLLED UNCLASSIFIED)\b|\b(?:TOP SECRET|SECRET|CONFIDENTIAL)//"
)
DRONE_SUBCATEGORY = "UAV/UAS"
EMPTY_ROWS_TO_STOP = 200  # the sheet's used range runs past a million empty rows


class StrategicFormatError(ValueError):
    """The workbook no longer looks like the PiX strategic-competition export."""


class MarkedContentError(ValueError):
    """A cell carries a control marking: not open-source (hard rule 1); the owner decides."""


@dataclass
class Parsed:
    rows: int = 0
    kept: int = 0
    dropped_rule4: list[str] = field(default_factory=list)  # Object_IDs, never names of people
    no_point: int = 0
    by_country: Counter[str] = field(default_factory=Counter)


def _text(value: Any) -> str | None:
    if value is None:
        return None
    out = " ".join(str(value).split())
    return out or None


def _float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _date(value: Any) -> dt.date | None:
    """ "15 September 2023" (the file's form), or a cell Excel already read as a date."""
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    text_value = _text(value)
    if not text_value:
        return None
    for fmt in ("%d %B %Y", "%B %d, %Y", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(text_value, fmt).replace(tzinfo=dt.UTC).date()
        except ValueError:
            continue
    return None


def rule4_dropped(country_iso3: str, name: str) -> bool:
    """A partner government's security, police or surveillance site (hard rule 4)."""
    return country_iso3 in PARTNERS and bool(SECURITY_SITE.search(name))


def _sources(row: dict[str, Any]) -> list[dict[str, str]]:
    out = []
    for n in range(1, 12):
        title, url = _text(row.get(f"Source_{n}")), _text(row.get(f"Source_{n}_URL"))
        if title or url:
            out.append({"title": title or url or "", "url": url or ""})
    return out


def parse(content: bytes, stats: Parsed) -> list[dict[str, Any]]:
    """Rows to store; raises on a changed layout or a control marking."""
    wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    try:
        ws = wb.worksheets[0]
        rows = ws.iter_rows(values_only=True)
        header = [str(h).strip() if h is not None else "" for h in next(rows, ())]
        missing = [c for c in REQUIRED if c not in header]
        if missing:
            raise StrategicFormatError(f"{ws.title}: missing columns {missing}")
        out: list[dict[str, Any]] = []
        empty = 0
        for values in rows:
            if not any(v not in (None, "") for v in values):
                empty += 1
                if empty >= EMPTY_ROWS_TO_STOP:
                    break
                continue
            empty = 0
            row = dict(zip(header, values, strict=False))
            for value in values:
                if isinstance(value, str) and (mark := MARKINGS.search(value)):
                    raise MarkedContentError(
                        f"row {row.get('Object_ID')}: a control marking ({mark[0]!r}); nothing "
                        "was stored. Hard rule 1: the owner decides whether this file may be used."
                    )
            stats.rows += 1
            out.append(row)
    finally:
        wb.close()
    kept = []
    for row in out:
        key, name = _text(row.get("Object_ID")), _text(row.get("Site_Name"))
        country = COUNTRIES.get(_text(row.get("Country_Territory")) or "")
        nation = _text(row.get("Actor_Nation"))
        if not key or not name or not country or not nation:
            raise StrategicFormatError(f"row {key}: no ID, name, known country or actor nation")
        if rule4_dropped(country, name):
            stats.dropped_rule4.append(key)
            continue
        lat, lon = _float(row.get("Lat")), _float(row.get("Lon"))
        point = (
            f"SRID=4326;POINT({lon} {lat})"
            if lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180
            else None
        )
        stats.no_point += point is None
        sources = _sources(row)
        subcat_2 = _text(row.get("Subcategory_2"))
        kept.append({
            "source_key": key,
            "source_url": sources[0]["url"] if sources else None,
            "name": name[:512],
            "alt_name": (_text(row.get("Alt_Name")) or "")[:512] or None,
            "actor_name": _text(row.get("Actor_Name")) or "",
            "actor_nation": nation[:32],
            "actor_type": (_text(row.get("Actor_Type")) or "")[:64] or None,
            "category": (_text(row.get("Category")) or "Other")[:64],
            "subcategory": (_text(row.get("Subcategory_1")) or "")[:64] or None,
            "subcategory_2": (subcat_2 or "")[:64] or None,
            "drone_supply": subcat_2 == DRONE_SUBCATEGORY,
            "status": (_text(row.get("Status")) or "")[:32] or None,
            "country_iso3": country,
            "admin1_name": (_text(row.get("Admin_1")) or "")[:128] or None,
            "city": (_text(row.get("City_Village")) or "")[:128] or None,
            "location_precision": (_text(row.get("Location_Precision")) or "")[:32] or None,
            "geom": point,
            "description": _text(row.get("Description")),
            "dates": {k: v for k, c in DATE_COLUMNS.items() if (v := _text(row.get(c)))},
            "last_updated": _date(row.get("Last_Date_Updated")),
            "sources": sources,
        })  # fmt: skip
        stats.kept += 1
        stats.by_country[country] += 1
    return kept


def _store(rows: list[dict[str, Any]], sid: int, now: dt.datetime) -> tuple[int, int, int]:
    """Upsert every row, delete sites the new file no longer has, and give Mexican sites the
    state their point falls in. Returns (inserted, updated, deleted)."""
    keys = [r["source_key"] for r in rows]
    with session_factory()() as session, session.begin():
        existing = set(
            session.scalars(select(StrategicSite.source_key).where(StrategicSite.source_id == sid))
        )
        if rows:
            stmt = insert(StrategicSite).values(
                [r | {"source_id": sid, "retrieved_at": now} for r in rows]
            )
            update_cols = {c: stmt.excluded[c] for c in rows[0] if c != "source_key"}
            session.execute(
                stmt.on_conflict_do_update(
                    index_elements=[StrategicSite.source_id, StrategicSite.source_key],
                    set_=update_cols | {"retrieved_at": now, "updated_at": func.now()},
                )
            )
        result = session.execute(
            delete(StrategicSite).where(
                StrategicSite.source_id == sid, StrategicSite.source_key.not_in(keys)
            )
        )
        gone = int(getattr(result, "rowcount", 0) or 0)
        # Mexican states from the point (reference_areas holds Mexico's admin1 polygons).
        session.execute(
            text(
                "UPDATE strategic_sites s SET admin1_code = a.admin1_code "
                "FROM reference_areas a WHERE s.source_id = :sid AND s.country_iso3 = 'MEX' "
                "AND s.geom IS NOT NULL AND a.area_type = 'admin1' AND a.country_iso3 = 'MEX' "
                "AND ST_Intersects(a.geom::geometry, s.geom::geometry)"
            ),
            {"sid": sid},
        )
    inserted = len(set(keys) - existing)
    return inserted, len(keys) - inserted, gone


def run_file(path: Path) -> int:
    content = path.expanduser().read_bytes()
    sha = sha256_bytes(content)
    entry: dict[str, Any] = {"name": path.name, "sha256": sha}
    with ingest_run(JOB, source_slug=SOURCE, params={"files": []}) as run:
        if file_already_ingested(JOB, sha):
            run.params["files"].append(entry | {"skipped": "already ingested"})
            return 0
        stats = Parsed()
        rows = parse(content, stats)  # raises before anything is written
        snap = write_raw("strategic", run.id, path.name, content)
        run.raw_paths.append(str(snap.path))
        with session_factory()() as session:
            sid = source_id(session, SOURCE)
        inserted, updated, deleted = _store(rows, sid, dt.datetime.now(dt.UTC))
        run.inserted, run.updated, run.deleted = inserted, updated, deleted
        entry |= {
            "rows": stats.rows, "kept": stats.kept, "dropped_rule4": stats.dropped_rule4,
            "no_point": stats.no_point, "by_country": dict(stats.by_country),
        }  # fmt: skip
        run.params["files"].append(entry)
        log.info("strategic %s: %s", path.name, entry)
    return 0
