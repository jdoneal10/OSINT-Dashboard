"""Mexico infrastructure points from the owner's PiX export (ADR 0018).

    make ingest SOURCE=infrastructure FILE=path/to/MEX_Infrastructure.csv

The export compiles OpenStreetMap and NGA GeoNames points (about a million rows). Each row
keeps its own origin and link; the file is copied to ``data/raw/infrastructure/`` first.

Hard rule 4: security-force positions never enter the table. Dropped at import: the whole
"Military and Security" category except prisons (police stations, military bases, airbases,
naval bases, military schools, checkpoints) and the "Border" category (border posts and inland
customs checkpoints; ports of entry are already a layer from BTS/CBP).

The export repeats rows (about 284,000 exact copies) and gives some objects two classifications
at one point, so the record key is the PiX ID plus category, subtype and feature: copies collapse
and each classification is kept. "Name Unknown" is stored as no name.

``major`` marks the sites shown when the map is zoomed out (substations, power plants,
refineries, pipelines, ports, dams...). Dense features (power towers and poles, bridges, bus
stops) load only when zoomed in.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import logging
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert

from app.db.models import InfrastructureSite
from app.db.session import session_factory
from app.ingest.raw import sha256_bytes, write_raw
from app.ingest.runs import file_already_ingested, ingest_run, source_id

log = logging.getLogger(__name__)

SOURCE = "pix-infrastructure"
JOB = "infrastructure"
BATCH = 5000
HEADER = ("PIX_ID", "NAME", "ALT_NAME", "FEATURE", "SUBTYPE", "CATEGORY", "LAT", "LON",
          "SOURCE", "SOURCE_LINK", "MARKING", "DATE_UPDATED")  # fmt: skip

# Hard rule 4 (ADR 0018): security-force positions. Prisons are kept (TCO action against them,
# jailbreaks and riots, is threat activity; their locations are public).
DROP_CATEGORIES = {"Border"}
DROP_UNLESS_FEATURE = {"Military and Security": {"Prison"}}

# Shown when zoomed out. Subtypes are kept whole; for a few, only the named features.
MAJOR_SUBTYPES = {
    "Power Station", "Refinery", "Pipeline", "Oil Field or Oil Well", "Port", "Dam",
    "Diplomatic Facility", "Television Station", "Radio Station", "Refugee or IDP Camp",
    "Waste Treatment Facility",
}  # fmt: skip
MAJOR_FEATURES = {
    "Power Plant", "Gas Power Generator", "Hydroelectric Power Plant", "Nuclear Power Plant",
    "Coal Power Plant", "Oil Pumping Station", "Fuel Tank Farm", "Airport", "Prison",
    "Railroad Station", "Communication Center", "Water Treatment Plant",
}  # fmt: skip


class InfrastructureFormatError(ValueError):
    """The file does not have the PiX infrastructure columns."""


def dropped(category: str, feature: str) -> bool:
    """True for a security-force position (hard rule 4)."""
    if category in DROP_CATEGORIES:
        return True
    keep = DROP_UNLESS_FEATURE.get(category)
    return keep is not None and feature not in keep


def is_major(subtype: str, feature: str) -> bool:
    return subtype in MAJOR_SUBTYPES or feature in MAJOR_FEATURES


UNKNOWN_NAMES = {"name unknown", "unknown", ""}


def _name(value: str) -> str | None:
    value = value.strip()
    return None if value.lower() in UNKNOWN_NAMES else value[:512]


def record_key(pix_id: str, category: str, subtype: str, feature: str) -> str:
    return f"{pix_id}|{category}|{subtype}|{feature}"[:512]


def _date(value: str) -> dt.date | None:
    try:
        return dt.date.fromisoformat(value[:10]) if value else None
    except ValueError:
        return None


@dataclass
class Parsed:
    rows: int = 0
    kept: int = 0
    dropped_rule4: int = 0
    dropped_marked: int = 0
    dropped_bad: int = 0
    by_category: dict[str, int] = field(default_factory=dict)


def parse(text: str, stats: Parsed) -> Iterator[dict[str, Any]]:
    reader = csv.DictReader(io.StringIO(text))
    missing = [c for c in HEADER if c not in (reader.fieldnames or [])]
    if missing:
        raise InfrastructureFormatError(f"missing columns: {', '.join(missing)}")
    for row in reader:
        stats.rows += 1
        if row["MARKING"].strip():
            # A control marking would mean the row is not open-source (hard rule 1): never kept.
            stats.dropped_marked += 1
            continue
        category, feature = row["CATEGORY"].strip(), row["FEATURE"].strip()
        if dropped(category, feature):
            stats.dropped_rule4 += 1
            continue
        try:
            lat, lon = float(row["LAT"]), float(row["LON"])
        except ValueError:
            stats.dropped_bad += 1
            continue
        if not (-90 <= lat <= 90 and -180 <= lon <= 180) or not row["PIX_ID"].strip():
            stats.dropped_bad += 1
            continue
        stats.kept += 1
        stats.by_category[category] = stats.by_category.get(category, 0) + 1
        subtype = row["SUBTYPE"].strip()
        yield {
            "source_key": record_key(row["PIX_ID"].strip(), category, subtype, feature),
            "source_url": row["SOURCE_LINK"].strip() or None,
            "name": _name(row["NAME"]),
            "alt_name": _name(row["ALT_NAME"]),
            "feature": feature[:128],
            "subtype": subtype[:128],
            "category": category[:64],
            "major": is_major(subtype, feature),
            "geom": f"SRID=4326;POINT({lon} {lat})",
            "origin": row["SOURCE"].strip()[:64] or "unknown",
            "origin_updated": _date(row["DATE_UPDATED"]),
        }


def _upsert(rows: list[dict[str, Any]], sid: int, now: dt.datetime) -> int:
    # One row per key within a statement (the export repeats rows).
    unique = {r["source_key"]: r for r in rows}
    values = [r | {"source_id": sid, "retrieved_at": now} for r in unique.values()]
    stmt = insert(InfrastructureSite).values(values)
    stmt = stmt.on_conflict_do_update(
        constraint="uq_infrastructure_source_key",
        set_={c: stmt.excluded[c] for c in (
            "name", "alt_name", "feature", "subtype", "category", "major", "geom", "origin",
            "origin_updated", "source_url", "retrieved_at")} | {"updated_at": func.now()},
    )  # fmt: skip
    with session_factory()() as session, session.begin():
        session.execute(stmt)
    return len(values)


def run_file(path: Path) -> int:
    content = path.read_bytes()
    sha = sha256_bytes(content)
    entry: dict[str, Any] = {"name": path.name, "sha256": sha}
    with ingest_run(JOB, source_slug=SOURCE, params={"files": []}) as run:
        if file_already_ingested(JOB, sha):
            run.params["files"].append(entry | {"skipped": "already ingested"})
            return 0
        snap = write_raw("infrastructure", run.id, path.name, content)
        run.raw_paths.append(str(snap.path))
        with session_factory()() as session:
            sid = source_id(session, SOURCE)
        stats = Parsed()
        now = dt.datetime.now(dt.UTC)
        batch: list[dict[str, Any]] = []
        for row in parse(content.decode("utf-8", errors="replace"), stats):
            batch.append(row)
            if len(batch) >= BATCH:
                run.inserted += _upsert(batch, sid, now)
                batch = []
        if batch:
            run.inserted += _upsert(batch, sid, now)
        entry |= {
            "rows": stats.rows, "kept": stats.kept, "dropped_rule4": stats.dropped_rule4,
            "dropped_marked": stats.dropped_marked, "dropped_bad": stats.dropped_bad,
            "by_category": stats.by_category,
        }  # fmt: skip
        run.params["files"].append(entry)
        log.info(
            "infrastructure %s: %s",
            path.name,
            {k: v for k, v in entry.items() if k != "by_category"},
        )
    return 0
