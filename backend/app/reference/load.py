"""Load cited reference data from ``data/reference/`` into PostGIS. Idempotent.

Files (each optional; missing files are skipped with a warning):
- ``aoi_*.geojson``      → ``reference_areas`` (upsert on slug)
- ``nodes.geojson``      → ``nodes`` (upsert on slug)
- ``actor_aliases.yaml`` → ``actors`` + ``actor_aliases`` (upsert; aliases are synced
  per actor, so an alias removed from the YAML is removed from the database)
- ``sources.yaml``       → ``sources`` (upsert on slug; Admiralty reliability grades)
- ``border_adjacency.yaml`` → merged into USBP sector ``nodes.properties``
  (``adjacent_admin1``, ``field_office``, ``adjacency_method``)
- ``edges.yaml``         → ``edges`` (corridor links between node slugs; upsert on
  from, to and mode; links removed from the YAML are deleted)
- ``watchlist.yaml``     → ``watchlist`` (upsert on slug; entries removed from the YAML are
  deleted, and seizures pointing at them are unlinked)

Validation runs over every file before anything is written; an uncited entry aborts the load.

Run: ``uv run python -m app.reference.load`` (or ``make seed``).
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from shapely.geometry import MultiPolygon, Polygon, shape
from shapely.geometry.base import BaseGeometry
from sqlalchemy import delete, func, select, type_coerce, update
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.models import (
    Actor,
    ActorAlias,
    Edge,
    Node,
    ReferenceArea,
    Seizure,
    Source,
    WatchlistItem,
)
from app.db.session import session_factory
from app.reference.normalize import normalize_alias
from app.reference.schemas import (
    ActorFile,
    AdjacencyFile,
    AliasEntry,
    AreaCollection,
    EdgeFile,
    Geometry,
    NodeCollection,
    SourceFile,
    TradeEventFile,
    WatchlistFile,
)

log = logging.getLogger(__name__)


class ReferenceDataError(ValueError):
    """Reference data failed validation; nothing was written."""


@dataclass
class LoadReport:
    areas: int = 0
    nodes: int = 0
    actors: int = 0
    aliases: int = 0
    sources: int = 0
    adjacency: int = 0
    watchlist: int = 0
    edges: int = 0
    skipped_files: list[str] = field(default_factory=list)


@dataclass
class _Parsed:
    areas: list[AreaCollection] = field(default_factory=list)
    nodes: NodeCollection | None = None
    actors: ActorFile | None = None
    sources: SourceFile | None = None
    adjacency: AdjacencyFile | None = None
    watchlist: WatchlistFile | None = None
    edges: EdgeFile | None = None
    trade_events: TradeEventFile | None = None


def _ewkt(geom: BaseGeometry) -> Any:
    return func.ST_GeogFromText(f"SRID=4326;{geom.wkt}")


def _to_shape(geometry: Geometry, where: str) -> BaseGeometry:
    geom = shape(geometry.model_dump())
    if not geom.is_valid:
        raise ReferenceDataError(f"{where}: invalid geometry")
    return geom


def _as_multipolygon(geom: BaseGeometry, where: str) -> MultiPolygon:
    if isinstance(geom, Polygon):
        return MultiPolygon([geom])
    if isinstance(geom, MultiPolygon):
        return geom
    raise ReferenceDataError(f"{where}: expected Polygon or MultiPolygon, got {geom.geom_type}")


def _read(path: Path) -> Any:
    try:
        text = path.read_text(encoding="utf-8")
        return yaml.safe_load(text) if path.suffix in {".yaml", ".yml"} else json.loads(text)
    except (OSError, ValueError, yaml.YAMLError) as exc:
        raise ReferenceDataError(f"{path.name}: unreadable ({exc})") from exc


def _validate[M](model: type[M], path: Path) -> M:
    try:
        return model.model_validate(_read(path))  # type: ignore[attr-defined,no-any-return]
    except ReferenceDataError:
        raise
    except ValueError as exc:  # pydantic.ValidationError subclasses ValueError
        raise ReferenceDataError(f"{path.name}: {exc}") from exc


def _optional[M](model: type[M], path: Path, skipped: list[str]) -> M | None:
    """The validated file, or None (recorded in ``skipped``) when it is absent."""
    if path.is_file():
        return _validate(model, path)
    skipped.append(path.name)
    return None


def parse_reference_dir(ref_dir: Path) -> tuple[_Parsed, list[str]]:
    """Validate every reference file. Raises ``ReferenceDataError`` on the first bad file."""
    parsed = _Parsed()
    skipped: list[str] = []

    aoi_files = sorted(ref_dir.glob("aoi_*.geojson"))
    if not aoi_files:
        skipped.append("aoi_*.geojson")
    parsed.areas = [_validate(AreaCollection, p) for p in aoi_files]
    parsed.nodes = _optional(NodeCollection, ref_dir / "nodes.geojson", skipped)

    parsed.actors = _optional(ActorFile, ref_dir / "actor_aliases.yaml", skipped)
    if parsed.actors:
        slugs = {a.slug for a in parsed.actors.actors}
        for actor in parsed.actors.actors:
            if actor.parent and actor.parent not in slugs:
                raise ReferenceDataError(
                    f"actor_aliases.yaml: {actor.slug} has unknown parent {actor.parent!r}"
                )

    parsed.sources = _optional(SourceFile, ref_dir / "sources.yaml", skipped)
    if parsed.sources:
        _check_unique([s.slug for s in parsed.sources.sources], "source slug")

    parsed.adjacency = _optional(AdjacencyFile, ref_dir / "border_adjacency.yaml", skipped)
    _check_adjacency(parsed, "border_adjacency.yaml")

    parsed.watchlist = _optional(WatchlistFile, ref_dir / "watchlist.yaml", skipped)
    if parsed.watchlist:
        _check_unique([i.slug for i in parsed.watchlist.items], "watchlist slug")
        _check_unique([i.name for i in parsed.watchlist.items], "watchlist name")

    parsed.edges = _optional(EdgeFile, ref_dir / "edges.yaml", skipped)
    _check_edges(parsed)

    parsed.trade_events = _optional(TradeEventFile, ref_dir / "trade_events.yaml", skipped)
    _check_trade_events(parsed)

    _check_unique([f.properties.slug for c in parsed.areas for f in c.features], "area slug")
    if parsed.nodes:
        _check_unique([f.properties.slug for f in parsed.nodes.features], "node slug")
    return parsed, skipped


def _check_trade_events(parsed: _Parsed) -> None:
    """Every event names watchlist items that exist and applies to something."""
    if parsed.trade_events is None:
        return
    items = {i.slug for i in parsed.watchlist.items} if parsed.watchlist else set()
    for event in parsed.trade_events.events:
        where = f"trade_events.yaml: {event.slug}"
        if not event.applies_to.items and not event.applies_to.roles:
            raise ReferenceDataError(f"{where} applies to nothing")
        unknown = [s for s in event.applies_to.items if s not in items]
        if unknown:
            raise ReferenceDataError(f"{where} names unknown watchlist items {unknown}")
    _check_unique([e.slug for e in parsed.trade_events.events], "trade event slug")


def trade_events(ref_dir: Path) -> TradeEventFile | None:
    """The validated policy-event markers (not stored in the database; read where shown)."""
    skipped: list[str] = []
    parsed = _Parsed(
        watchlist=_optional(WatchlistFile, ref_dir / "watchlist.yaml", skipped),
        trade_events=_optional(TradeEventFile, ref_dir / "trade_events.yaml", skipped),
    )
    _check_trade_events(parsed)
    return parsed.trade_events


def _check_edges(parsed: _Parsed) -> None:
    if parsed.edges is None:
        return
    slugs = {f.properties.slug for f in parsed.nodes.features} if parsed.nodes else set()
    keys: list[str] = []
    for edge in parsed.edges.edges:
        for slug in (edge.from_node, edge.to_node):
            if slug not in slugs:
                raise ReferenceDataError(f"edges.yaml: unknown node {slug!r}")
        if edge.from_node == edge.to_node:
            raise ReferenceDataError(f"edges.yaml: {edge.from_node} links to itself")
        keys.append(f"{edge.from_node}>{edge.to_node}/{edge.mode}")
    _check_unique(keys, "edge")


def _check_adjacency(parsed: _Parsed, filename: str) -> None:
    if parsed.adjacency is None:
        return
    node_types = (
        {f.properties.slug: f.properties.node_type for f in parsed.nodes.features}
        if parsed.nodes
        else {}
    )
    mx_codes = {
        f.properties.admin1_code
        for c in parsed.areas
        for f in c.features
        if f.properties.country_iso3 == "MEX"
    }
    for entry in parsed.adjacency.sectors:
        if node_types.get(entry.sector) != "usbp_sector":
            raise ReferenceDataError(f"{filename}: {entry.sector!r} is not a usbp_sector node")
        if entry.field_office and node_types.get(entry.field_office) != "ofo_field_office":
            raise ReferenceDataError(
                f"{filename}: {entry.field_office!r} is not an ofo_field_office node"
            )
        unknown = set(entry.adjacent_admin1) - mx_codes
        if unknown:
            raise ReferenceDataError(f"{filename}: unknown Mexican admin1 codes {sorted(unknown)}")


def _check_unique(values: list[str], label: str) -> None:
    seen: set[str] = set()
    for v in values:
        if v in seen:
            raise ReferenceDataError(f"duplicate {label}: {v}")
        seen.add(v)


def _load_areas(session: Session, collections: list[AreaCollection]) -> int:
    count = 0
    for collection in collections:
        for feature in collection.features:
            p = feature.properties
            geom = _as_multipolygon(_to_shape(feature.geometry, p.slug), p.slug)
            values = {
                "slug": p.slug,
                "name": p.name,
                "area_type": p.area_type,
                "country_iso3": p.country_iso3,
                "admin1_code": p.admin1_code,
                "phase": p.phase,
                "geom": _ewkt(geom),
                "sources": [c.model_dump(mode="json") for c in p.sources],
            }
            stmt = insert(ReferenceArea).values(**values)
            session.execute(
                stmt.on_conflict_do_update(
                    index_elements=[ReferenceArea.slug],
                    set_={k: stmt.excluded[k] for k in values if k != "slug"}
                    | {"updated_at": func.now()},
                )
            )
            count += 1
    return count


def _load_nodes(session: Session, collection: NodeCollection) -> int:
    for feature in collection.features:
        p = feature.properties
        point: BaseGeometry | None = None
        area: MultiPolygon | None = None
        if feature.geometry is not None:
            geom = _to_shape(feature.geometry, p.slug)
            if feature.geometry.type == "Point":
                point = geom
            else:
                area = _as_multipolygon(geom, p.slug)
                point = area.representative_point()
        values = {
            "slug": p.slug,
            "name": p.name,
            "node_type": p.node_type,
            "code": p.code,
            "country_iso3": p.country_iso3,
            "admin1_code": p.admin1_code,
            "point": _ewkt(point) if point is not None else None,
            "area": _ewkt(area) if area is not None else None,
            "properties": p.attributes,
            "sources": [c.model_dump(mode="json") for c in p.sources],
        }
        stmt = insert(Node).values(**values)
        session.execute(
            stmt.on_conflict_do_update(
                index_elements=[Node.slug],
                set_={k: stmt.excluded[k] for k in values if k != "slug"}
                | {"updated_at": func.now()},
            )
        )
    return len(collection.features)


def _load_actors(session: Session, actor_file: ActorFile) -> tuple[int, int]:
    alias_count = 0
    ids: dict[str, int] = {}
    # Two passes so a parent may appear after its child in the file.
    for actor in actor_file.actors:
        values = {
            "slug": actor.slug,
            "canonical_name": actor.canonical_name,
            "actor_type": actor.actor_type,
            "country_iso3": actor.country_iso3,
            "description": actor.description,
            "sources": [c.model_dump(mode="json") for c in actor.sources],
        }
        stmt = insert(Actor).values(**values)
        actor_id = session.execute(
            stmt.on_conflict_do_update(
                index_elements=[Actor.slug],
                set_={k: stmt.excluded[k] for k in values if k != "slug"}
                | {"updated_at": func.now()},
            ).returning(Actor.id)
        ).scalar_one()
        ids[actor.slug] = actor_id

    for actor in actor_file.actors:
        actor_id = ids[actor.slug]
        session.execute(
            update(Actor)
            .where(Actor.id == actor_id)
            .values(parent_id=ids[actor.parent] if actor.parent else None)
        )
        wanted: dict[str, tuple[str, str | None]] = {}
        for entry in [*actor.alias_entries(), AliasEntry(alias=actor.canonical_name)]:
            key = normalize_alias(entry.alias)
            if key and key not in wanted:
                wanted[key] = (entry.alias, entry.language)
        session.execute(
            delete(ActorAlias).where(
                ActorAlias.actor_id == actor_id,
                ActorAlias.alias_normalized.not_in(list(wanted)),
            )
        )
        citations = [c.model_dump(mode="json") for c in actor.sources]
        for key, (alias, language) in wanted.items():
            stmt = insert(ActorAlias).values(
                actor_id=actor_id,
                alias=alias,
                alias_normalized=key,
                language=language,
                sources=citations,
            )
            session.execute(
                stmt.on_conflict_do_update(
                    constraint="uq_actor_aliases_actor_id_alias_normalized",
                    set_={
                        "alias": stmt.excluded.alias,
                        "language": stmt.excluded.language,
                        "sources": stmt.excluded.sources,
                        "updated_at": func.now(),
                    },
                )
            )
        alias_count += len(wanted)
    return len(actor_file.actors), alias_count


def _load_sources(session: Session, source_file: SourceFile) -> int:
    for entry in source_file.sources:
        values = {
            "slug": entry.slug,
            "name": entry.name,
            "source_type": entry.source_type,
            "reliability": entry.reliability,
            "homepage_url": str(entry.homepage_url) if entry.homepage_url else None,
            "terms_url": str(entry.terms_url) if entry.terms_url else None,
            "license_notes": entry.license_notes,
            "redistribution_allowed": entry.redistribution_allowed,
        }
        stmt = insert(Source).values(**values)
        session.execute(
            stmt.on_conflict_do_update(
                index_elements=[Source.slug],
                set_={k: stmt.excluded[k] for k in values if k != "slug"}
                | {"updated_at": func.now()},
            )
        )
    return len(source_file.sources)


def _load_adjacency(session: Session, adjacency: AdjacencyFile) -> int:
    citations = [c.model_dump(mode="json") for c in adjacency.sources]
    for entry in adjacency.sectors:
        patch = {
            "adjacent_admin1": entry.adjacent_admin1,
            "field_office": entry.field_office,
            "adjacency_method": adjacency.method,
            "adjacency_sources": citations,
        }
        session.execute(
            update(Node)
            .where(Node.slug == entry.sector)
            .values(properties=Node.properties.op("||")(type_coerce(patch, JSONB)))
        )
    return len(adjacency.sectors)


def _load_watchlist(session: Session, watchlist: WatchlistFile) -> int:
    slugs = [i.slug for i in watchlist.items]
    gone = select(WatchlistItem.id).where(WatchlistItem.slug.not_in(slugs))
    session.execute(update(Seizure).where(Seizure.chemical_id.in_(gone)).values(chemical_id=None))
    session.execute(delete(WatchlistItem).where(WatchlistItem.slug.not_in(slugs)))
    for item in watchlist.items:
        values = {
            "slug": item.slug,
            "name": item.name,
            "aliases": item.aliases,
            "cas_number": item.cas,
            "hs_code": item.hs,
            "hs_specific": item.hs_specific,
            "control_status": item.control,
            "role": item.role,
            "notes": item.notes,
            "sources": [c.model_dump(mode="json") for c in item.sources],
        }
        stmt = insert(WatchlistItem).values(**values)
        session.execute(
            stmt.on_conflict_do_update(
                index_elements=[WatchlistItem.slug],
                set_={k: stmt.excluded[k] for k in values if k != "slug"}
                | {"updated_at": func.now()},
            )
        )
    return len(watchlist.items)


def _load_edges(session: Session, edge_file: EdgeFile) -> int:
    ids = {slug: node_id for slug, node_id in session.execute(select(Node.slug, Node.id))}
    wanted: set[tuple[int, int, str]] = set()
    for edge in edge_file.edges:
        key = (ids[edge.from_node], ids[edge.to_node], edge.mode)
        wanted.add(key)
        values = {
            "from_node_id": key[0],
            "to_node_id": key[1],
            "mode": key[2],
            "notes": edge.notes,
            "sources": [c.model_dump(mode="json") for c in edge.sources],
        }
        stmt = insert(Edge).values(**values)
        session.execute(
            stmt.on_conflict_do_update(
                index_elements=[Edge.from_node_id, Edge.to_node_id, Edge.mode],
                set_={"notes": stmt.excluded.notes, "sources": stmt.excluded.sources}
                | {"updated_at": func.now()},
            )
        )
    rows = session.execute(select(Edge.id, Edge.from_node_id, Edge.to_node_id, Edge.mode))
    gone = [row_id for row_id, a, b, mode in rows if (a, b, mode) not in wanted]
    if gone:
        session.execute(delete(Edge).where(Edge.id.in_(gone)))
    return len(edge_file.edges)


def load_reference(session: Session, ref_dir: Path) -> LoadReport:
    """Validate everything first, then write in the caller's transaction."""
    parsed, skipped = parse_reference_dir(ref_dir)
    report = LoadReport(skipped_files=skipped)
    if parsed.sources:
        report.sources = _load_sources(session, parsed.sources)
    report.areas = _load_areas(session, parsed.areas)
    if parsed.nodes:
        report.nodes = _load_nodes(session, parsed.nodes)
    if parsed.actors:
        report.actors, report.aliases = _load_actors(session, parsed.actors)
    if parsed.adjacency:
        report.adjacency = _load_adjacency(session, parsed.adjacency)
    if parsed.watchlist:
        report.watchlist = _load_watchlist(session, parsed.watchlist)
    if parsed.edges:
        report.edges = _load_edges(session, parsed.edges)
    return report


def table_counts(session: Session) -> dict[str, int]:
    return {
        model.__tablename__: session.scalar(select(func.count()).select_from(model)) or 0
        for model in (Source, ReferenceArea, Node, Actor, ActorAlias, WatchlistItem, Edge)
    }


def main() -> int:
    settings = get_settings()
    configure_logging(settings.log_level)
    try:
        with session_factory()() as session, session.begin():
            report = load_reference(session, settings.reference_dir)
            counts = table_counts(session)
    except ReferenceDataError as exc:
        log.error("reference data rejected, nothing written: %s", exc)
        return 1
    for name in report.skipped_files:
        log.warning("skipped missing reference file: %s", name)
    log.info(
        "loaded %d sources, %d areas, %d nodes, %d actors, %d aliases, %d adjacency, "
        "%d watchlist, %d edges; totals %s",
        report.sources,
        report.areas,
        report.nodes,
        report.actors,
        report.aliases,
        report.adjacency,
        report.watchlist,
        report.edges,
        counts,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
