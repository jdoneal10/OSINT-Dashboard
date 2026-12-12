"""Annotated map snapshots: chosen records on the dashboard map, exported as a PNG.

GET /snapshots                 specs in ``data/snapshots/`` (gitignored), newest first
GET /snapshots/{name}          one spec, each item's location resolved from its record
PUT /snapshots/{name}/png      save the dashboard's export next to the spec
GET /snapshots/{name}/png      the saved PNG of a map snapshot or an analysis page
POST /snapshots/{name}/render  render an analysis page (``<name>.page.json``) to its PNG

Analysis pages (``app.reports.analysis_page``) are the sheets with no map: a watch-item
scorecard and CBP charts. They are listed beside the map snapshots with ``kind`` "analysis".

A spec is analytic text written for the owner (an initial look, not finished intelligence).
Locations come from the stored records at the source's precision, so a snapshot never places
a record more precisely than its source did. An item may give an explicit point only for a
place its record names (a port of entry, say) and must say so in its text. The classification
banner is drawn by the page and cannot be set by a spec (hard rule 7).
"""

from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path
from typing import Annotated, Literal, Self

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from geoalchemy2 import Geometry
from pydantic import BaseModel, Field, ValidationError, model_validator
from sqlalchemy import cast, func, null, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import Event, EventCluster, Seizure, Source
from app.db.session import get_session
from app.reports import analysis_page

router = APIRouter(prefix="/snapshots", tags=["snapshots"])
DB = Annotated[Session, Depends(get_session)]

NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
MAX_PNG_BYTES = 25 * 1024 * 1024
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
# Event geocode precision 3 is admin1 (state) or coarser.
STATE_PRECISION = 3

# The chart palette (app/reports/charts/style.py SERIES), by name, so specs stay readable.
Color = Literal["blue", "orange", "aqua", "yellow", "magenta", "green", "violet", "red"]
LonLat = tuple[Annotated[float, Field(ge=-180, le=180)], Annotated[float, Field(ge=-90, le=90)]]


class Category(BaseModel):
    key: str = Field(pattern=r"^[a-z0-9_-]{1,32}$")
    label: str = Field(min_length=1, max_length=60)
    color: Color


class RecordRef(BaseModel):
    kind: Literal["event", "seizure", "cluster"]
    id: int = Field(gt=0)


class Item(BaseModel):
    n: int = Field(ge=1, le=99)
    category: str
    text: str = Field(min_length=1, max_length=400)
    record: RecordRef | None = None
    # A place the record names, more exact than its geocode (e.g. a named port of entry).
    at: LonLat | None = None
    # Override when the record's precision is not stored (seizures) or is known to be coarse.
    state_level: bool | None = None
    badge: tuple[float, float] = (0.8, 0.6)  # degrees from the point to the numbered badge

    @model_validator(mode="after")
    def _located(self) -> Self:
        if self.record is None and self.at is None:
            raise ValueError("an item needs a record or an explicit point")
        return self


class Area(BaseModel):
    category: str
    center: LonLat
    radius: tuple[float, float] = Field(description="semi-axes in degrees (lon, lat)")
    angle: float = 0  # degrees, counterclockwise


class Arrow(BaseModel):
    category: str
    start: LonLat
    end: LonLat
    curve: float = Field(default=0, ge=-1, le=1)
    dashed: bool = False


class MapLabel(BaseModel):
    text: str = Field(min_length=1, max_length=60)
    at: LonLat
    category: str | None = None


class SnapshotSpec(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    subtitle: str = Field(default="", max_length=200)
    bounds: tuple[LonLat, LonLat] = ((-118.5, 14.0), (-86.5, 34.0))
    categories: list[Category] = Field(min_length=1, max_length=8)
    items: list[Item] = Field(min_length=1, max_length=40)
    areas: list[Area] = Field(default_factory=list, max_length=12)
    arrows: list[Arrow] = Field(default_factory=list, max_length=20)
    labels: list[MapLabel] = Field(default_factory=list, max_length=20)
    judgments: list[str] = Field(default_factory=list, max_length=6)
    notes: str = Field(default="", max_length=600)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        keys = {c.key for c in self.categories}
        if len(keys) != len(self.categories):
            raise ValueError("category keys must be unique")
        used = [i.category for i in self.items] + [a.category for a in self.areas]
        used += [a.category for a in self.arrows] + [m.category for m in self.labels if m.category]
        if unknown := sorted(set(used) - keys):
            raise ValueError(f"unknown categories: {', '.join(unknown)}")
        return self


class ResolvedItem(Item):
    lon: float
    lat: float
    state_level: bool  # always decided once resolved
    source: str | None = None


class Snapshot(BaseModel):
    name: str
    spec: SnapshotSpec
    items: list[ResolvedItem]
    sources: list[str]
    acled: bool  # any ACLED record: the page adds ACLED's attribution (ADR 0006)
    png_saved_at: dt.datetime | None


class SnapshotSummary(BaseModel):
    name: str
    title: str
    kind: Literal["map", "analysis"] = "map"
    modified: dt.datetime
    png_saved_at: dt.datetime | None


class SavedPng(BaseModel):
    path: str
    bytes: int


def snapshots_dir() -> Path:
    return get_settings().data_snapshots_dir


def _check_name(name: str) -> str:
    if not NAME.match(name):
        raise HTTPException(422, "snapshot names are lowercase letters, digits and hyphens")
    return name


def _mtime(path: Path) -> dt.datetime | None:
    return dt.datetime.fromtimestamp(path.stat().st_mtime, dt.UTC) if path.exists() else None


def load_spec(name: str) -> SnapshotSpec:
    path = snapshots_dir() / f"{_check_name(name)}.json"
    if not path.is_file():
        raise HTTPException(404, f"no snapshot spec {path.name} in data/snapshots/")
    try:
        return SnapshotSpec.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (json.JSONDecodeError, ValidationError) as exc:
        raise HTTPException(422, f"{path.name} is not a valid snapshot spec: {exc}") from exc


def _locate(session: Session, ref: RecordRef) -> tuple[float, float, int | None, str] | None:
    """(lon, lat, geocode precision or None, source slug) for a record, or None if missing."""
    if ref.kind == "event":
        point = cast(Event.geom, Geometry)
        row = session.execute(
            select(func.ST_X(point), func.ST_Y(point), Event.geo_precision, Source.slug)
            .join(Source, Source.id == Event.source_id)
            .where(Event.id == ref.id, Event.geom.is_not(None))
        ).first()
    elif ref.kind == "seizure":
        point = cast(Seizure.geom, Geometry)
        # Seizures store no geocode precision; a spec marks a coarse one with ``state_level``.
        row = session.execute(
            select(func.ST_X(point), func.ST_Y(point), null(), Source.slug)
            .join(Source, Source.id == Seizure.source_id)
            .where(Seizure.id == ref.id, Seizure.geom.is_not(None))
        ).first()
    else:
        point = cast(EventCluster.centroid, Geometry)
        best = (
            select(func.min(Event.geo_precision))
            .where(Event.cluster_id == EventCluster.id)
            .scalar_subquery()
        )
        slug = (
            select(func.min(Source.slug))
            .join(Event, Event.source_id == Source.id)
            .where(Event.cluster_id == EventCluster.id)
            .scalar_subquery()
        )
        row = session.execute(
            select(func.ST_X(point), func.ST_Y(point), best, slug).where(
                EventCluster.id == ref.id, EventCluster.centroid.is_not(None)
            )
        ).first()
    if row is None:
        return None
    lon, lat, precision, slug = row
    return float(lon), float(lat), precision, str(slug)


def _acled_slugs_in_clusters(session: Session, cluster_ids: list[int]) -> set[str]:
    if not cluster_ids:
        return set()
    rows = session.scalars(
        select(Source.slug)
        .join(Event, Event.source_id == Source.id)
        .where(Event.cluster_id.in_(cluster_ids))
        .distinct()
    )
    return set(rows)


def resolve(session: Session, name: str, spec: SnapshotSpec) -> Snapshot:
    items: list[ResolvedItem] = []
    slugs: set[str] = set()
    missing: list[str] = []
    for item in spec.items:
        precision: int | None = None
        slug: str | None = None
        record_point: tuple[float, float] | None = None
        if item.record is not None:
            found = _locate(session, item.record)
            if found is None:
                missing.append(f"{item.record.kind} {item.record.id}")
                continue
            lon, lat, precision, slug = found
            slugs.add(slug)
            record_point = (lon, lat)
        # The spec validator guarantees a record or an explicit point.
        lon_lat = item.at or record_point or (0.0, 0.0)
        state_level = (
            item.state_level
            if item.state_level is not None
            else (precision is not None and precision >= STATE_PRECISION and item.at is None)
        )
        fields = item.model_dump(exclude={"state_level"})
        items.append(
            ResolvedItem(
                **fields, lon=lon_lat[0], lat=lon_lat[1], state_level=state_level, source=slug
            )
        )
    if missing:
        raise HTTPException(422, f"records not found or without a location: {', '.join(missing)}")
    clusters = [i.record.id for i in spec.items if i.record and i.record.kind == "cluster"]
    slugs |= _acled_slugs_in_clusters(session, clusters)
    names = {
        slug: name
        for slug, name in session.execute(
            select(Source.slug, Source.name).where(Source.slug.in_(slugs))
        )
    }
    png = snapshots_dir() / f"{name}.png"
    return Snapshot(
        name=name, spec=spec, items=items, sources=sorted(names[s] for s in slugs if s in names),
        acled="acled" in slugs, png_saved_at=_mtime(png),
    )  # fmt: skip


@router.get("", response_model=list[SnapshotSummary])
def list_snapshots() -> list[SnapshotSummary]:
    root = snapshots_dir()
    out: list[SnapshotSummary] = []
    for path in sorted(root.glob("*.json")) if root.is_dir() else []:
        if not NAME.match(path.stem):
            continue
        try:
            title = SnapshotSpec.model_validate_json(path.read_text(encoding="utf-8")).title
        except ValidationError:
            title = f"{path.name} (invalid spec)"
        modified = dt.datetime.fromtimestamp(path.stat().st_mtime, dt.UTC)
        saved = _mtime(path.with_suffix(".png"))
        out.append(
            SnapshotSummary(name=path.stem, title=title, modified=modified, png_saved_at=saved)
        )
    for path in sorted(root.glob(f"*{analysis_page.SUFFIX}")) if root.is_dir() else []:
        name = path.name.removesuffix(analysis_page.SUFFIX)
        if not NAME.match(name):
            continue
        try:
            title = analysis_page.AnalysisSpec.model_validate_json(
                path.read_text(encoding="utf-8")
            ).title
        except ValidationError:
            title = f"{path.name} (invalid analysis page)"
        out.append(
            SnapshotSummary(
                name=name,
                title=title,
                kind="analysis",
                modified=dt.datetime.fromtimestamp(path.stat().st_mtime, dt.UTC),
                png_saved_at=_mtime(snapshots_dir() / f"{name}.png"),
            )
        )
    return sorted(out, key=lambda s: s.modified, reverse=True)


@router.get("/{name}", response_model=Snapshot)
def get_snapshot(name: str, session: DB) -> Snapshot:
    return resolve(session, name, load_spec(name))


@router.get("/{name}/png", response_class=FileResponse)
def get_png(name: str) -> FileResponse:
    path = snapshots_dir() / f"{_check_name(name)}.png"
    if not path.is_file():
        raise HTTPException(404, f"no {path.name} in data/snapshots/")
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-store"})


def _one_kind(name: str) -> None:
    """A map snapshot and an analysis page share ``<name>.png``, so a name serves one kind."""
    if (snapshots_dir() / f"{name}.json").is_file() and analysis_page.spec_path(name).is_file():
        raise HTTPException(
            409, f"{name}.json and {name}{analysis_page.SUFFIX} would share {name}.png; rename one"
        )


def _relative(path: Path) -> str:
    root = get_settings().repo_root
    return str(path.relative_to(root) if path.is_relative_to(root) else path)


@router.post("/{name}/render", response_model=SavedPng)
def render_analysis(name: str, session: DB) -> SavedPng:
    """Render an analysis page from its spec and current data, saving the PNG."""
    spec_file = analysis_page.spec_path(_check_name(name))
    _one_kind(name)
    if not spec_file.is_file():
        raise HTTPException(404, f"no analysis page {spec_file.name} in data/snapshots/")
    try:
        spec = analysis_page.load(name)
    except (json.JSONDecodeError, ValidationError) as exc:
        raise HTTPException(422, f"{spec_file.name} is not a valid analysis page: {exc}") from exc
    png = analysis_page.render(session, spec)
    path = snapshots_dir() / f"{name}.png"
    tmp = path.with_suffix(".png.part")
    tmp.write_bytes(png)
    tmp.replace(path)
    return SavedPng(path=_relative(path), bytes=len(png))


@router.put("/{name}/png", response_model=SavedPng)
async def save_png(name: str, request: Request) -> SavedPng:
    load_spec(name)  # only a known spec gets an export
    _one_kind(name)
    body = await request.body()
    if len(body) > MAX_PNG_BYTES:
        raise HTTPException(413, "export larger than 25 MB")
    if not body.startswith(PNG_SIGNATURE):
        raise HTTPException(415, "body is not a PNG")
    path = snapshots_dir() / f"{name}.png"
    tmp = path.with_suffix(".png.part")
    tmp.write_bytes(body)
    tmp.replace(path)
    rel = path.relative_to(get_settings().repo_root) if path.is_relative_to(
        get_settings().repo_root) else path  # fmt: skip
    return SavedPng(path=str(rel), bytes=len(body))
