"""Reference layers as GeoJSON, read from PostGIS."""

from __future__ import annotations

import json
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from geoalchemy2 import Geometry
from pydantic import BaseModel
from sqlalchemy import cast, func, select
from sqlalchemy.orm import Session

from app.db.models import NODE_TYPES, Edge, InfrastructureSite, Node, ReferenceArea
from app.db.session import get_session

router = APIRouter(prefix="/reference", tags=["reference"])

_PRECISION = 5  # ~1 m; plenty for reference layers and keeps payloads small


class Feature(BaseModel):
    type: Literal["Feature"] = "Feature"
    id: str
    geometry: dict[str, Any] | None
    properties: dict[str, Any]


class FeatureCollection(BaseModel):
    type: Literal["FeatureCollection"] = "FeatureCollection"
    features: list[Feature]


def _geojson(column: Any) -> Any:
    return func.ST_AsGeoJSON(cast(column, Geometry), _PRECISION)


@router.get("/aoi", response_model=FeatureCollection)
def aoi(
    session: Annotated[Session, Depends(get_session)],
    phase: Annotated[int, Query(ge=1, le=5)] = 1,
) -> FeatureCollection:
    """State-level (admin1) area-of-interest polygons for the given phase and earlier ones,
    each with a ``label_point`` (one per area, so multi-part states get a single label).
    Municipalities are served separately by ``/reference/municipalities``."""
    label = func.ST_PointOnSurface(cast(ReferenceArea.geom, Geometry))
    rows = session.execute(
        select(ReferenceArea, _geojson(ReferenceArea.geom), func.ST_X(label), func.ST_Y(label))
        .where(ReferenceArea.phase <= phase, ReferenceArea.area_type == "admin1")
        .order_by(ReferenceArea.country_iso3, ReferenceArea.name)
    ).all()
    return FeatureCollection(
        features=[
            Feature(
                id=area.slug,
                geometry=json.loads(geom),
                properties={
                    "slug": area.slug,
                    "name": area.name,
                    "area_type": area.area_type,
                    "country_iso3": area.country_iso3,
                    "admin1_code": area.admin1_code,
                    "phase": area.phase,
                    "label_point": [round(x, _PRECISION), round(y, _PRECISION)],
                    "sources": area.sources,
                },
            )
            for area, geom, x, y in rows
        ]
    )


MUNICIPAL_TOLERANCE = 0.004  # degrees (~400 m): national choropleth, not boundary analysis


@router.get("/municipalities", response_model=FeatureCollection)
def municipalities(
    session: Annotated[Session, Depends(get_session)],
    admin1: Annotated[list[str] | None, Query(description="e.g. MX-SIN")] = None,
) -> FeatureCollection:
    """Mexican municipalities (INEGI) simplified for choropleths. Feature id = cvegeo."""
    geom = func.ST_AsGeoJSON(
        func.ST_SimplifyPreserveTopology(cast(ReferenceArea.geom, Geometry), MUNICIPAL_TOLERANCE),
        3,
    )
    stmt = select(
        ReferenceArea.admin2_code, ReferenceArea.name, ReferenceArea.admin1_code, geom
    ).where(ReferenceArea.area_type == "admin2", ReferenceArea.admin2_code.is_not(None))
    if admin1:
        stmt = stmt.where(ReferenceArea.admin1_code.in_(admin1))
    rows = session.execute(stmt.order_by(ReferenceArea.admin2_code)).all()
    return FeatureCollection(
        features=[
            Feature(
                id=code,
                geometry=json.loads(g),
                properties={"code": code, "name": name, "admin1_code": a1},
            )
            for code, name, a1, g in rows
        ]
    )


@router.get("/nodes", response_model=FeatureCollection)
def nodes(
    session: Annotated[Session, Depends(get_session)],
    node_type: Annotated[list[str] | None, Query()] = None,
) -> FeatureCollection:
    """Corridor nodes. Area nodes return their polygon plus a label point; nodes with no
    public geometry (USBP sectors, ADR 0002) return ``geometry: null``."""
    stmt = select(
        Node,
        _geojson(func.coalesce(Node.area, Node.point)),
        func.ST_X(cast(Node.point, Geometry)),
        func.ST_Y(cast(Node.point, Geometry)),
    ).order_by(Node.node_type, Node.name)
    if node_type:
        stmt = stmt.where(Node.node_type.in_([t for t in node_type if t in NODE_TYPES]))
    rows = session.execute(stmt).all()
    return FeatureCollection(
        features=[
            Feature(
                id=node.slug,
                geometry=json.loads(geom) if geom is not None else None,
                properties={
                    "slug": node.slug,
                    "name": node.name,
                    "node_type": node.node_type,
                    "code": node.code,
                    "country_iso3": node.country_iso3,
                    "admin1_code": node.admin1_code,
                    "label_point": (
                        [round(x, _PRECISION), round(y, _PRECISION)] if x is not None else None
                    ),
                    "attributes": node.properties,
                    "sources": node.sources,
                },
            )
            for node, geom, x, y in rows
        ]
    )


def _display_points(session: Session) -> dict[int, tuple[float, float]]:
    """A point to draw each node at. Nodes with a point use it. State-level regions use a
    point inside their admin1 reference area; field offices, which have no public geometry
    (ADR 0002), use the mean of their state's port-of-entry points. Display only."""
    nodes = session.execute(
        select(
            Node.id,
            Node.node_type,
            Node.admin1_code,
            func.ST_X(cast(Node.point, Geometry)),
            func.ST_Y(cast(Node.point, Geometry)),
        )
    ).all()
    surface = {
        code: (x, y)
        for code, x, y in session.execute(
            select(
                ReferenceArea.admin1_code,
                func.ST_X(func.ST_PointOnSurface(cast(ReferenceArea.geom, Geometry))),
                func.ST_Y(func.ST_PointOnSurface(cast(ReferenceArea.geom, Geometry))),
            ).where(ReferenceArea.area_type == "admin1")
        )
    }
    poe: dict[str, list[tuple[float, float]]] = {}
    for _, node_type, code, x, y in nodes:
        if node_type == "poe" and code and x is not None:
            poe.setdefault(code, []).append((x, y))
    points: dict[int, tuple[float, float]] = {}
    for node_id, node_type, code, x, y in nodes:
        if x is not None:
            points[node_id] = (x, y)
        elif node_type in {"lab_region", "transit_hub"} and code in surface:
            points[node_id] = surface[code]
        elif node_type == "ofo_field_office" and poe.get(code or ""):
            xs, ys = zip(*poe[code or ""], strict=True)
            points[node_id] = (sum(xs) / len(xs), sum(ys) / len(ys))
    return points


@router.get("/corridors", response_model=FeatureCollection)
def corridors(session: Annotated[Session, Depends(get_session)]) -> FeatureCollection:
    """The cited corridor graph (Phase 4): each edge as a line between its nodes' display
    points, then each node on an edge as a point. Edges report a link, not a volume."""
    points = _display_points(session)
    edges = session.scalars(select(Edge).order_by(Edge.id)).all()
    node_ids = {i for e in edges for i in (e.from_node_id, e.to_node_id)}
    nodes = {n.id: n for n in session.scalars(select(Node).where(Node.id.in_(node_ids)))}

    def pt(node_id: int) -> list[float] | None:
        p = points.get(node_id)
        return [round(p[0], _PRECISION), round(p[1], _PRECISION)] if p else None

    features: list[Feature] = []
    for e in edges:
        a, b = pt(e.from_node_id), pt(e.to_node_id)
        features.append(
            Feature(
                id=f"edge-{e.id}",
                geometry={"type": "LineString", "coordinates": [a, b]} if a and b else None,
                properties={
                    "kind": "edge",
                    "from": nodes[e.from_node_id].slug,
                    "to": nodes[e.to_node_id].slug,
                    "mode": e.mode,
                    "notes": e.notes,
                    "sources": e.sources,
                },
            )
        )
    for node_id in sorted(node_ids):
        n, p = nodes[node_id], pt(node_id)
        features.append(
            Feature(
                id=n.slug,
                geometry={"type": "Point", "coordinates": p} if p else None,
                properties={
                    "kind": "node",
                    "slug": n.slug,
                    "name": n.name,
                    "node_type": n.node_type,
                    "admin1_code": n.admin1_code,
                    "drawn_at": "point" if n.point is not None else "display point",
                    "attributes": n.properties,
                    "sources": n.sources,
                },
            )
        )
    return FeatureCollection(features=features)


class AdjacencyOut(BaseModel):
    sector: str
    name: str
    adjacent_admin1: list[str]
    field_office: str | None
    method: str | None
    sources: list[dict[str, Any]]


@router.get("/adjacency", response_model=list[AdjacencyOut])
def adjacency(session: Annotated[Session, Depends(get_session)]) -> list[AdjacencyOut]:
    """USBP sector -> adjacent Mexican states and paired OFO field office (analyst-derived)."""
    rows = session.scalars(
        select(Node).where(Node.node_type == "usbp_sector").order_by(Node.name)
    ).all()
    return [
        AdjacencyOut(
            sector=n.slug,
            name=n.name,
            adjacent_admin1=n.properties.get("adjacent_admin1", []),
            field_office=n.properties.get("field_office"),
            method=n.properties.get("adjacency_method"),
            sources=n.properties.get("adjacency_sources", []),
        )
        for n in rows
    ]


# --------------------------------------------------------------------------- infrastructure

# Below this zoom only major sites are sent (substations, plants, refineries, pipelines, ports,
# dams...); power towers and poles alone are over half a million points (ADR 0018).
INFRA_DENSE_ZOOM = 10.0
INFRA_LIMIT_MAX = 20000
INFRA_ATTRIBUTION = (
    "Infrastructure: © OpenStreetMap contributors (ODbL); NGA GeoNames; compiled by PiX"
)


class InfrastructureCollection(FeatureCollection):
    truncated: bool
    attribution: str = INFRA_ATTRIBUTION


class InfrastructureCategory(BaseModel):
    category: str
    sites: int
    major: int


def _bbox(value: str | None) -> tuple[float, float, float, float] | None:
    if not value:
        return None
    try:
        w, s_, e, n = (float(v) for v in value.split(","))
    except ValueError:
        return None
    return w, s_, e, n


@router.get("/infrastructure", response_model=InfrastructureCollection)
def infrastructure(
    session: Annotated[Session, Depends(get_session)],
    bbox: Annotated[str | None, Query(description="minLon,minLat,maxLon,maxLat")] = None,
    category: Annotated[list[str] | None, Query()] = None,
    zoom: Annotated[float, Query(ge=0, le=24)] = 0,
    limit: Annotated[int, Query(ge=1, le=INFRA_LIMIT_MAX)] = 5000,
) -> InfrastructureCollection:
    """Mapped infrastructure points in view (ADR 0018): major sites only below
    ``INFRA_DENSE_ZOOM``, every site above it. Security-force positions are never stored."""
    point = cast(InfrastructureSite.geom, Geometry)
    stmt = select(InfrastructureSite, func.ST_X(point), func.ST_Y(point)).order_by(
        InfrastructureSite.major.desc(), InfrastructureSite.id
    )
    box = _bbox(bbox)
    if box:
        stmt = stmt.where(func.ST_Intersects(point, func.ST_MakeEnvelope(*box, 4326)))
    if category:
        stmt = stmt.where(InfrastructureSite.category.in_(category))
    if zoom < INFRA_DENSE_ZOOM:
        stmt = stmt.where(InfrastructureSite.major.is_(True))
    rows = session.execute(stmt.limit(limit + 1)).all()
    return InfrastructureCollection(
        truncated=len(rows) > limit,
        features=[
            Feature(
                id=str(site.id),
                geometry={"type": "Point", "coordinates": [round(x, _PRECISION),
                                                           round(y, _PRECISION)]},
                properties={
                    "id": site.id, "name": site.name, "feature": site.feature,
                    "subtype": site.subtype, "category": site.category, "major": site.major,
                    "origin": site.origin, "source_url": site.source_url,
                },
            )
            for site, x, y in rows[:limit]
        ],
    )  # fmt: skip


@router.get("/infrastructure/categories", response_model=list[InfrastructureCategory])
def infrastructure_categories(
    session: Annotated[Session, Depends(get_session)],
) -> list[InfrastructureCategory]:
    rows = session.execute(
        select(
            InfrastructureSite.category,
            func.count(),
            func.count().filter(InfrastructureSite.major.is_(True)),
        )
        .group_by(InfrastructureSite.category)
        .order_by(func.count().desc())
    ).all()
    return [InfrastructureCategory(category=c, sites=n, major=m) for c, n, m in rows]
