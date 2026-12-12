"""Strategic-competition context layer (ADR 0011): Chinese, Russian and Iranian state-linked sites
in Mexico, joined to the route and unmanned-systems views.

GET /strategic/sites            the map layer: sites as GeoJSON (Mexico unless ``country``)
GET /strategic/corridor-nodes   state-linked sites near each corridor port, airport or crossing
GET /strategic/drone-supply     commercial drone supply sites by state, beside drone activity

Context only: a site near a route or a drone retailer in a state is not evidence of TCO
activity or of diversion. No alerts, scoring or INTSUM sections about state actors. Central
America waits for Phase 5's AOI.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from geoalchemy2 import Geometry
from pydantic import BaseModel
from sqlalchemy import cast, func, select
from sqlalchemy.orm import Session

from app.db.models import Event, Node, ReferenceArea, StrategicSite
from app.db.session import get_session

router = APIRouter(prefix="/strategic", tags=["strategic"])
DB = Annotated[Session, Depends(get_session)]

ATTRIBUTION = (
    "State-linked sites: Pixtoday (PiX) compilation, export of 2026-11-14; each site cites its "
    "own sources."
)
NOTICE = (
    "Context, not TCO activity: a state-linked operator near a route, or a drone retailer in a "
    "state, is not evidence of trafficking or of diversion (ADR 0011)."
)
NODE_TYPES = ("seaport", "airport", "poe")
# The route join is about who runs the logistics at a node: terminal operators, shipping lines,
# logistics firms (the compilation's Transportation category). Everything else nearby in a city
# (chambers of commerce, retailers) says nothing about a route; the map layer still shows it.
ROUTE_CATEGORY = "Transportation"
_PRECISION = 5


class SiteSummary(BaseModel):
    id: int
    name: str
    actor_name: str
    actor_nation: str
    actor_type: str | None
    category: str
    subcategory: str | None
    status: str | None
    city: str | None
    location_precision: str | None
    source_title: str | None
    source_url: str | None
    n_sources: int


class SiteFeature(BaseModel):
    type: Literal["Feature"] = "Feature"
    id: str
    geometry: dict[str, Any]
    properties: dict[str, Any]


class SiteCollection(BaseModel):
    type: Literal["FeatureCollection"] = "FeatureCollection"
    features: list[SiteFeature]
    attribution: str = ATTRIBUTION
    notice: str = NOTICE


class NodeSite(SiteSummary):
    distance_km: float


class CorridorNode(BaseModel):
    slug: str
    name: str
    node_type: str
    sites: list[NodeSite]


class CorridorNodesOut(BaseModel):
    radius_km: float
    nodes: list[CorridorNode]
    attribution: str = ATTRIBUTION
    notice: str = NOTICE


class StateSupply(BaseModel):
    admin1_code: str
    state: str
    sites: list[SiteSummary]
    drone_events: int


class DroneSupplyOut(BaseModel):
    states: list[StateSupply]
    unplaced: int  # supply sites with no point or outside Mexico's states
    events_note: str
    attribution: str = ATTRIBUTION
    notice: str = NOTICE


def _summary(site: StrategicSite) -> dict[str, Any]:
    first = (site.sources or [{}])[0]
    return {
        "id": site.id, "name": site.name, "actor_name": site.actor_name,
        "actor_nation": site.actor_nation, "actor_type": site.actor_type,
        "category": site.category, "subcategory": site.subcategory, "status": site.status,
        "city": site.city, "location_precision": site.location_precision,
        "source_title": first.get("title") or None, "source_url": first.get("url") or None,
        "n_sources": len(site.sources or []),
    }  # fmt: skip


@router.get("/sites", response_model=SiteCollection)
def sites(
    session: DB,
    country: Annotated[str, Query(pattern=r"^[A-Z]{3}$")] = "MEX",
    drone_supply: bool | None = None,
) -> SiteCollection:
    point = cast(StrategicSite.geom, Geometry)
    stmt = (
        select(StrategicSite, func.ST_X(point), func.ST_Y(point))
        .where(StrategicSite.country_iso3 == country, StrategicSite.geom.is_not(None))
        .order_by(StrategicSite.id)
    )
    if drone_supply is not None:
        stmt = stmt.where(StrategicSite.drone_supply.is_(drone_supply))
    return SiteCollection(
        features=[
            SiteFeature(
                id=str(site.id),
                geometry={"type": "Point",
                          "coordinates": [round(x, _PRECISION), round(y, _PRECISION)]},
                properties=_summary(site) | {"drone_supply": site.drone_supply},
            )
            for site, x, y in session.execute(stmt)
        ]
    )  # fmt: skip


@router.get("/corridor-nodes", response_model=CorridorNodesOut)
def corridor_nodes(
    session: DB, radius_km: Annotated[float, Query(gt=0, le=50)] = 10.0
) -> CorridorNodesOut:
    """Mexican transportation and logistics sites (terminal operators, shipping lines) within
    ``radius_km`` of each corridor seaport, airport or crossing."""
    distance = func.ST_Distance(Node.point, StrategicSite.geom)
    rows = session.execute(
        select(Node.slug, Node.name, Node.node_type, StrategicSite, distance)
        .join(StrategicSite, func.ST_DWithin(Node.point, StrategicSite.geom, radius_km * 1000))
        .where(
            Node.node_type.in_(NODE_TYPES),
            StrategicSite.country_iso3 == "MEX",
            StrategicSite.category == ROUTE_CATEGORY,
        )
        .order_by(Node.slug, distance)
    ).all()
    nodes: dict[str, CorridorNode] = {}
    for slug, name, node_type, site, metres in rows:
        node = nodes.setdefault(slug, CorridorNode(slug=slug, name=name, node_type=node_type,
                                                   sites=[]))  # fmt: skip
        node.sites.append(NodeSite(**_summary(site), distance_km=round(metres / 1000, 1)))
    ordered = sorted(nodes.values(), key=lambda n: (-len(n.sites), n.name))
    return CorridorNodesOut(radius_km=radius_km, nodes=ordered)


@router.get("/drone-supply", response_model=DroneSupplyOut)
def drone_supply(session: DB) -> DroneSupplyOut:
    """Commercial drone supply sites in Mexico by state, beside the drone events on record
    there (the unmanned-systems view's join)."""
    supply = list(
        session.scalars(
            select(StrategicSite)
            .where(StrategicSite.drone_supply.is_(True), StrategicSite.country_iso3 == "MEX")
            .order_by(StrategicSite.name)
        )
    )
    by_state: dict[str, list[StrategicSite]] = defaultdict(list)
    unplaced = 0
    for site in supply:
        if site.admin1_code:
            by_state[site.admin1_code].append(site)
        else:
            unplaced += 1
    names = dict(
        session.execute(
            select(ReferenceArea.admin1_code, ReferenceArea.name).where(
                ReferenceArea.area_type == "admin1", ReferenceArea.admin1_code.in_(list(by_state))
            )
        ).all()
    )
    counts = dict(
        session.execute(
            select(Event.admin1_code, func.count())
            .where(Event.uxs_activity.is_not(None), Event.admin1_code.in_(list(by_state)))
            .group_by(Event.admin1_code)
        ).all()
    )
    first, last = session.execute(
        select(func.min(Event.event_date), func.max(Event.event_date)).where(
            Event.uxs_activity.is_not(None)
        )
    ).one()
    states = [
        StateSupply(
            admin1_code=code,
            state=names.get(code, code),
            sites=[SiteSummary(**_summary(s)) for s in sites_],
            drone_events=int(counts.get(code, 0)),
        )
        for code, sites_ in by_state.items()
    ]
    states.sort(key=lambda s: (-len(s.sites), s.state))
    span = f"{first:%Y-%m-%d} to {last:%Y-%m-%d}" if first and last else "none on record"
    return DroneSupplyOut(
        states=states,
        unplaced=unplaced,
        events_note=(
            f"Drone events on record per state, all sources ({span}); ACLED event data lags "
            "about a year and news collection starts 2026-11-11. Retail presence measures the "
            "commercial market, not diversion to TCOs."
        ),
    )
