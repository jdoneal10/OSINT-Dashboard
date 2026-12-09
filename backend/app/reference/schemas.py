"""Validation schemas for committed reference data in ``data/reference/``.

CLAUDE.md hard rule 2: every reference entry carries a public source citation, so
``sources`` is required and non-empty on every entry. Loading fails on any violation.
"""

from __future__ import annotations

import datetime as dt
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator

from app.db.models import ACTOR_TYPES, EDGE_MODES, NODE_TYPES, WATCHLIST_ROLES


class Citation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=3)
    publisher: str = Field(min_length=2)
    url: HttpUrl
    accessed: dt.date
    note: str | None = None


Cited = list[Citation]


def _nonempty(v: Cited) -> Cited:
    if not v:
        raise ValueError("at least one public source citation is required")
    return v


# --------------------------------------------------------------------------- GeoJSON


class Geometry(BaseModel):
    type: Literal["Point", "Polygon", "MultiPolygon"]
    coordinates: list[Any]


class AreaProperties(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    name: str
    area_type: str
    country_iso3: str = Field(pattern=r"^[A-Z]{3}$")
    admin1_code: str | None = None
    phase: int = Field(ge=1, le=5)
    sources: Cited

    _cited = field_validator("sources")(_nonempty)


class AreaFeature(BaseModel):
    type: Literal["Feature"]
    geometry: Geometry
    properties: AreaProperties

    @field_validator("geometry")
    @classmethod
    def _polygonal(cls, g: Geometry) -> Geometry:
        if g.type == "Point":
            raise ValueError("reference areas must be Polygon or MultiPolygon")
        return g


class NodeProperties(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    name: str
    node_type: str
    code: str | None = None
    country_iso3: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    admin1_code: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)
    sources: Cited

    _cited = field_validator("sources")(_nonempty)

    @field_validator("node_type")
    @classmethod
    def _known_type(cls, v: str) -> str:
        if v not in NODE_TYPES:
            raise ValueError(f"node_type must be one of {NODE_TYPES}")
        return v


class NodeFeature(BaseModel):
    type: Literal["Feature"]
    geometry: Geometry | None  # null when no public geometry exists (ADR 0002)
    properties: NodeProperties


class AreaCollection(BaseModel):
    type: Literal["FeatureCollection"]
    features: list[AreaFeature]


class NodeCollection(BaseModel):
    type: Literal["FeatureCollection"]
    features: list[NodeFeature]


# --------------------------------------------------------------------------- actors


class AliasEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    alias: str = Field(min_length=1)
    language: str | None = None


class ActorEntry(BaseModel):
    """An organization. Hard rule 3: no private individuals as actors."""

    model_config = ConfigDict(extra="forbid")

    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    canonical_name: str
    actor_type: str
    country_iso3: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    parent: str | None = None
    description: str | None = None
    aliases: list[AliasEntry | str] = Field(default_factory=list)
    sources: Cited

    _cited = field_validator("sources")(_nonempty)

    @field_validator("actor_type")
    @classmethod
    def _known_type(cls, v: str) -> str:
        if v not in ACTOR_TYPES:
            raise ValueError(f"actor_type must be one of {ACTOR_TYPES}")
        return v

    def alias_entries(self) -> list[AliasEntry]:
        return [a if isinstance(a, AliasEntry) else AliasEntry(alias=a) for a in self.aliases]


class ActorFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = 1
    actors: list[ActorEntry]


# --------------------------------------------------------------------------- sources


class SourceEntry(BaseModel):
    """A data source with its Admiralty reliability grade and where its terms were read."""

    model_config = ConfigDict(extra="forbid")

    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    name: str
    source_type: Literal["api", "dataset", "rss", "web", "reference", "email"]
    reliability: Literal["A", "B", "C", "D", "E", "F"]
    homepage_url: HttpUrl | None = None
    terms_url: HttpUrl | None = None
    redistribution_allowed: bool = False
    license_notes: str | None = None
    sources: Cited

    _cited = field_validator("sources")(_nonempty)


class SourceFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = 1
    sources: list[SourceEntry]


# --------------------------------------------------------------------------- border adjacency


class AdjacencyEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sector: str  # node slug (usbp_sector)
    adjacent_admin1: list[str] = Field(min_length=1)  # reference_areas admin1 codes (MEX)
    field_office: str | None = None  # node slug (ofo_field_office)


class AdjacencyFile(BaseModel):
    """Analyst-derived sector ↔ Mexican state adjacency (labeled as such in the UI)."""

    model_config = ConfigDict(extra="forbid")

    version: int = 1
    method: str = Field(min_length=10)
    sources: Cited
    sectors: list[AdjacencyEntry]

    _cited = field_validator("sources")(_nonempty)


# --------------------------------------------------------------------------- watchlist


class WatchlistEntry(BaseModel):
    """A controlled chemical or a good TCOs procure (PLAN.md decision 23).

    ``hs`` is the HS subheading (``2933.37``) or heading (``8806``) as the cited source prints
    it; ``hs_specific`` says whether that code names the item itself or is a basket.
    """

    model_config = ConfigDict(extra="forbid")

    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$", max_length=64)
    name: str = Field(min_length=2, max_length=256)
    aliases: list[str] = Field(default_factory=list)
    role: str
    cas: str | None = Field(default=None, pattern=r"^\d{2,7}-\d{2}-\d$")
    hs: str | None = Field(default=None, pattern=r"^\d{4}(\.\d{2})?$")
    hs_specific: bool = False
    control: str | None = Field(default=None, max_length=128)
    notes: str | None = None
    sources: Cited

    _cited = field_validator("sources")(_nonempty)

    @field_validator("role")
    @classmethod
    def _known_role(cls, v: str) -> str:
        if v not in WATCHLIST_ROLES:
            raise ValueError(f"unknown role {v!r}; expected one of {WATCHLIST_ROLES}")
        return v


class WatchlistFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = 1
    # YAML anchors for shared citations; entries repeat them through aliases.
    citations: dict[str, Citation] = Field(default_factory=dict)
    items: list[WatchlistEntry]


# --------------------------------------------------------------------------- corridor edges


class EdgeEntry(BaseModel):
    """A corridor link two node slugs share, as a cited source reports it (Phase 4)."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    from_node: str = Field(alias="from", pattern=r"^[a-z0-9][a-z0-9-]*$")
    to_node: str = Field(alias="to", pattern=r"^[a-z0-9][a-z0-9-]*$")
    mode: str
    notes: str | None = None
    sources: Cited

    _cited = field_validator("sources")(_nonempty)

    @field_validator("mode")
    @classmethod
    def _known_mode(cls, v: str) -> str:
        if v not in EDGE_MODES:
            raise ValueError(f"mode must be one of {EDGE_MODES}")
        return v


class EdgeFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = 1
    citations: dict[str, Citation] = Field(default_factory=dict)
    edges: list[EdgeEntry]


# --------------------------------------------------------------------------- trade policy events


class AppliesTo(BaseModel):
    """Which watchlist items an event concerns: named items, whole roles, or both."""

    model_config = ConfigDict(extra="forbid")

    items: list[str] = Field(default_factory=list)
    roles: list[str] = Field(default_factory=list)

    @field_validator("roles")
    @classmethod
    def _known_roles(cls, v: list[str]) -> list[str]:
        unknown = [r for r in v if r not in WATCHLIST_ROLES]
        if unknown:
            raise ValueError(f"unknown roles {unknown}; expected some of {WATCHLIST_ROLES}")
        return v


class TradeEventEntry(BaseModel):
    """A dated control or reform marked on the precursor panel's trade charts (ADR 0019)."""

    model_config = ConfigDict(extra="forbid")

    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$", max_length=64)
    date: dt.date
    country: str = Field(pattern=r"^[A-Z]{3}$")
    title: str = Field(min_length=3, max_length=80)
    summary: str = Field(min_length=3)
    applies_to: AppliesTo
    sources: Cited

    _cited = field_validator("sources")(_nonempty)


class TradeEventFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = 1
    citations: dict[str, Citation] = Field(default_factory=dict)
    events: list[TradeEventEntry]
