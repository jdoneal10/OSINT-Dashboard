from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import Alert, Document, IngestRun, Source
from app.ingest import feeds as feed_registry
from app.ingest import news
from app.ingest.articles import canonical_url, upsert_document
from app.ingest.feeds import load_feeds
from app.ingest.http import PoliteClient
from app.ingest.runs import source_id

FIX = Path(__file__).parent / "fixtures" / "news"
ROBOTS = "User-agent: *\nDisallow: /private/\n"


@pytest.fixture(autouse=True)
def _test_registry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(feed_registry, "feeds_path", lambda: FIX / "feeds.yaml")


class Site:
    """Mock web: robots, feeds, listing, articles and GDELT."""

    def __init__(self) -> None:
        self.full_feed = (FIX / "full-feed.xml").read_bytes()
        self.calls: list[str] = []

    def handler(self, req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        self.calls.append(url)
        host, path = req.url.host, req.url.path
        if path == "/robots.txt":
            return httpx.Response(200, text=ROBOTS)
        routes = {
            ("full.example.org", "/feed/"): self.full_feed,
            ("press.example.org", "/rss"): (FIX / "press-feed.xml").read_bytes(),
            ("press.example.org", "/pr/synthetic-indictment"): (FIX / "article.html").read_bytes(),
            ("list.example.org", "/newsroom/all"): (FIX / "listing.html").read_bytes(),
            ("pay.example.org", "/rss.xml"): (FIX / "pay-feed.xml").read_bytes(),
            ("api.gdeltproject.org", "/api/v2/doc/doc"): (FIX / "gdelt.json").read_bytes(),
            ("yr.example.org", "/"): (FIX / "yearly-index.html").read_bytes(),
            ("yr.example.org", "/comunicados-de-prensa-2026/"): (
                FIX / "yearly-2026.html"
            ).read_bytes(),
            ("yr.example.org", "/comunicados-prensa-2025/"): (
                FIX / "yearly-2025.html"
            ).read_bytes(),
            ("yr.example.org", "/comunicados-de-prensa-2024/"): (
                FIX / "yearly-2024.html"
            ).read_bytes(),
        }
        if (
            host in ("list.example.org", "www.gd.example.org") and path not in ("/newsroom/all",)
        ) or (
            host == "yr.example.org"
            and path.startswith("/comunicado")
            and "comunicados" not in path
        ):
            return httpx.Response(
                200,
                content=(FIX / "article.html").read_bytes(),
                headers={"content-type": "text/html"},
            )
        body = routes.get((host, path))
        if body is None:
            return httpx.Response(404)
        ctype = "application/json" if path.endswith("/doc") else "text/html"
        return httpx.Response(200, content=body, headers={"content-type": ctype})

    def client(self) -> PoliteClient:
        return PoliteClient(
            transport=httpx.MockTransport(self.handler), min_interval=0, sleep=lambda _s: None
        )


def _docs(session: Session, slug: str) -> list[Document]:
    session.expire_all()
    return list(
        session.scalars(
            select(Document)
            .join(Source, Source.id == Document.source_id)
            .where(Source.slug == slug)
        )
    )


def _run(site: Site, *slugs: str) -> None:
    with site.client() as client:
        news.run_news(list(slugs) or None, client=client)


def test_repository_feeds_file_validates() -> None:
    feeds = load_feeds(get_settings().reference_dir / "feeds.yaml")
    assert {f.slug for f in feeds} >= {"doj", "insightcrime", "proceso", "milenio"}
    assert all(f.sources for f in feeds)


def test_canonical_url_drops_tracking_and_www() -> None:
    assert (
        canonical_url("https://WWW.Example.org/a/b?utm_source=rss&id=7#top")
        == "https://example.org/a/b?id=7"
    )


@pytest.mark.usefixtures("seeded")
def test_sync_sources_and_pending_feeds_skipped(session: Session) -> None:
    site = Site()
    _run(site)
    grades = dict(session.execute(select(Source.slug, Source.reliability)).all())
    assert grades["test-press"] == "A"
    assert grades["test-fulltext"] == "B"
    assert not any("pending.example.org" in c for c in site.calls)


def test_rss_with_full_content_needs_no_page_fetch(
    seeded: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(news, "MIN_FEED_TEXT_CHARS", 50)  # fixture content counts as full text
    site = Site()
    _run(site, "test-fulltext")
    (doc,) = _docs(seeded, "test-fulltext")
    assert "enfrentamiento entre grupos armados" in (doc.original_text or "")
    assert doc.canonical_url == "https://full.example.org/2026/11/enfrentamiento"
    assert (doc.language, doc.pipeline_status, doc.text_policy) == ("es", "new", "full")
    assert not any("/2026/11/enfrentamiento" in c for c in site.calls)


def test_summary_rss_fetches_article_and_respects_robots(seeded: Session) -> None:
    site = Site()
    _run(site, "test-press")
    docs = {d.source_key.rsplit("/", 1)[-1]: d for d in _docs(seeded, "test-press")}
    assert "synthetic indictment against members" in (
        docs["synthetic-indictment"].original_text or ""
    )
    assert docs["synthetic-indictment"].raw_path
    blocked = docs["blocked"]
    assert blocked.original_text is None  # robots.txt disallows /private/
    assert blocked.summary == "Teaser for a robots-blocked page."
    assert blocked.pipeline_status == "new"  # title + teaser still go to the pipeline
    assert not any("/private/blocked" in c for c in site.calls)


def test_rerun_is_idempotent_and_does_not_refetch(seeded: Session) -> None:
    site = Site()
    _run(site, "test-press")
    first = {d.id for d in _docs(seeded, "test-press")}
    _run(site, "test-press")
    assert {d.id for d in _docs(seeded, "test-press")} == first
    assert sum("/pr/synthetic-indictment" in c for c in site.calls) == 1


def test_changed_text_resets_pipeline_status(seeded: Session) -> None:
    site = Site()
    _run(site, "test-fulltext")
    (doc,) = _docs(seeded, "test-fulltext")
    doc.pipeline_status = "extracted"
    seeded.commit()

    _run(site, "test-fulltext")  # unchanged -> stays extracted (and is skipped as known)
    assert _docs(seeded, "test-fulltext")[0].pipeline_status == "extracted"

    with session_scope(seeded):
        doc = _docs(seeded, "test-fulltext")[0]
        doc.original_text = None  # force a re-fetch path for the changed content
    site.full_feed = site.full_feed.replace(b"tres muertos", b"cuatro muertos")
    _run(site, "test-fulltext")
    doc = _docs(seeded, "test-fulltext")[0]
    assert "cuatro muertos" in (doc.original_text or "")
    assert doc.pipeline_status == "new"


class session_scope:  # noqa: N801 — tiny helper context manager
    def __init__(self, session: Session) -> None:
        self.session = session

    def __enter__(self) -> Session:
        return self.session

    def __exit__(self, *exc: object) -> None:
        self.session.commit()


def test_listing_uses_link_pattern(seeded: Session) -> None:
    site = Site()
    _run(site, "test-listing")
    urls = sorted(d.source_url or "" for d in _docs(seeded, "test-listing"))
    assert urls == [
        "https://list.example.org/newsroom/local-media-release/officers-seize-synthetic-fentanyl",
        "https://list.example.org/newsroom/national-media-release/synthetic-national-release",
    ]


def test_an_undated_listing_takes_the_pages_stated_time(seeded: Session) -> None:
    """Noroeste's redesigned pages: the text extractor read 2026-12-01 from a stray date; the
    page's article:published_time is the publication time."""
    page = (
        (FIX / "article.html")
        .read_bytes()
        .replace(
            b'<meta name="date" content="2026-11-09">',
            b'<meta name="date" content="2026-12-01">'
            b'<meta property="article:published_time" content="2026-12-11T04:57:45Z">',
        )
    )

    class Stated(Site):
        def handler(self, req: httpx.Request) -> httpx.Response:
            host, path = req.url.host, req.url.path
            if host == "list.example.org" and path not in ("/newsroom/all", "/robots.txt"):
                return httpx.Response(200, content=page, headers={"content-type": "text/html"})
            return super().handler(req)

    _run(Stated(), "test-listing")
    stamps = {d.published_at for d in _docs(seeded, "test-listing")}
    assert stamps == {dt.datetime(2026, 12, 11, 4, 57, 45, tzinfo=dt.UTC)}


def test_gdelt_filters_domain_and_tracks_watermark(seeded: Session) -> None:
    site = Site()
    _run(site, "test-gdelt")
    docs = _docs(seeded, "test-gdelt")
    assert [d.source_url for d in docs] == ["https://www.gd.example.org/nacional/sintetico-1"]
    gdelt_call = next(c for c in site.calls if "gdeltproject" in c)
    assert "domain%3Agd.example.org" in gdelt_call
    run = seeded.scalars(select(IngestRun).where(IngestRun.job == "news-test-gdelt")).one()
    assert run.params["until"]

    _run(site, "test-gdelt")
    second = [c for c in site.calls if "gdeltproject" in c][-1]
    assert f"startdatetime={run.params['until'][:4]}" in second  # resumes from last run


def _gdelt_refusing(site: Site) -> None:
    original = site.handler

    def refuse(req: httpx.Request) -> httpx.Response:
        if req.url.host == "api.gdeltproject.org":
            site.calls.append(str(req.url))
            return httpx.Response(429)
        return original(req)

    site.handler = refuse  # type: ignore[method-assign]


def _gdelt_runs(session: Session) -> list[tuple[str, str | None]]:
    session.expire_all()
    rows = session.execute(
        select(IngestRun.status, IngestRun.error)
        .where(IngestRun.job == "news-test-gdelt")
        .order_by(IngestRun.id)
    ).all()
    return [(r.status, r.error) for r in rows]


def test_gdelt_429_without_prior_success_is_deferred(seeded: Session) -> None:
    """A feed that never succeeded queries the full lookback every run, so a refusal loses
    nothing (Noroeste's 429s were recorded as errors until 2026-11-24)."""
    site = Site()
    _gdelt_refusing(site)
    _run(site, "test-gdelt")
    ((status, error),) = _gdelt_runs(seeded)
    assert status == "deferred"
    assert error is not None
    assert "429" in error
    assert "no earlier success" in error


def test_gdelt_429_within_lookback_is_deferred_and_alerts_once_per_streak(
    seeded: Session,
) -> None:
    site = Site()
    _run(site, "test-gdelt")  # success sets the watermark
    _gdelt_refusing(site)
    for _ in range(3):
        _run(site, "test-gdelt")
    statuses = [s for s, _ in _gdelt_runs(seeded)]
    assert statuses == ["ok", "deferred", "deferred", "deferred"]
    alerts = seeded.scalars(select(Alert).where(Alert.rule == "feed_stalled")).all()
    assert len(alerts) == 1  # at the second miss, not again at the third
    assert alerts[0].linked_records == {"job": "news-test-gdelt", "misses": 2}

    site.handler = Site().handler  # type: ignore[method-assign]
    _run(site, "test-gdelt")  # recovery resumes from the last success's watermark
    _gdelt_refusing(site)
    _run(site, "test-gdelt")
    _run(site, "test-gdelt")
    assert len(seeded.scalars(select(Alert).where(Alert.rule == "feed_stalled")).all()) == 2


def test_gdelt_429_beyond_lookback_is_an_error(
    seeded: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    site = Site()
    _run(site, "test-gdelt")
    # the next run (6 h on) would start past a 1-hour lookback, so the gap is not covered
    monkeypatch.setattr(news, "GDELT_LOOKBACK", dt.timedelta(hours=1))
    _gdelt_refusing(site)
    _run(site, "test-gdelt")
    assert [s for s, _ in _gdelt_runs(seeded)] == ["ok", "error"]


def test_summary_policy_never_fetches_pages(seeded: Session) -> None:
    site = Site()
    _run(site, "test-paywall")
    (doc,) = _docs(seeded, "test-paywall")
    assert (doc.text_policy, doc.original_text, doc.summary) == (
        "summary",
        None,
        "Avance sintético.",
    )
    assert not any("/nota/1" in c for c in site.calls)


def test_one_failing_feed_does_not_stop_others(seeded: Session) -> None:
    site = Site()
    original = site.handler

    def flaky(req: httpx.Request) -> httpx.Response:
        if req.url.host == "press.example.org" and req.url.path == "/rss":
            return httpx.Response(500)
        return original(req)

    site.handler = flaky  # type: ignore[method-assign]
    _run(site, "test-press", "test-fulltext")
    assert _docs(seeded, "test-fulltext")
    statuses = dict(
        seeded.execute(
            select(IngestRun.job, IngestRun.status).where(IngestRun.job.like("news-%"))
        ).all()
    )
    assert statuses == {"news-test-press": "error", "news-test-fulltext": "ok"}


def test_teaser_only_feed_content_falls_back_to_article_page(
    seeded: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(news, "MIN_FEED_TEXT_CHARS", 10_000)  # fixture content counts as a teaser
    site = Site()
    original = site.handler

    def with_article(req: httpx.Request) -> httpx.Response:
        if req.url.host == "full.example.org" and req.url.path.startswith("/2026/"):
            site.calls.append(str(req.url))
            return httpx.Response(
                200,
                content=(FIX / "article.html").read_bytes(),
                headers={"content-type": "text/html"},
            )
        return original(req)

    site.handler = with_article  # type: ignore[method-assign]
    _run(site, "test-fulltext")
    (doc,) = _docs(seeded, "test-fulltext")
    assert "synthetic indictment against members" in (doc.original_text or "")
    assert any("/2026/11/enfrentamiento" in c for c in site.calls)


def test_listing_reads_links_from_a_javascript_listing() -> None:
    """gob.mx archives answer with JavaScript; cards come from ``.append("...")`` strings."""
    content = (FIX / "gobmx-listing.js").read_bytes()
    entries = news.parse_listing(
        content, "https://www.gob.mx/agencia/es/archivo/prensa", r"^/agencia/prensa/[a-z0-9-]+$"
    )
    assert [e.url for e in entries] == [
        "https://www.gob.mx/agencia/prensa/agencia-sintetica-asegura-dron-con-explosivos?idiom=es",
        "https://www.gob.mx/agencia/prensa/informe-sintetico-de-acciones-relevantes?idiom=es",
    ]  # the other agency's card and the pagination link are left out
    assert entries[0].title == "AGENCIA SINTÉTICA ASEGURA DRON CON EXPLOSIVOS EN MICHOACÁN"
    # 15:46 in Mexico City (UTC-6, no daylight saving) is 21:46 UTC.
    assert entries[0].published == dt.datetime(2026, 11, 20, 21, 46, tzinfo=dt.UTC)


def test_listing_skips_read_more_text_for_a_better_candidate() -> None:
    content = (
        b'<a href="/comunicado-1/" aria-label="Aduanas asegura cocaina">Seguir leyendo</a>'
        b'<a href="/comunicado-2/">Leer m&aacute;s &raquo;</a>'
    )
    entries = news.parse_listing(content, "https://www.anam.gob.mx/", r"^/comunicado-\d/$")
    assert [e.title for e in entries] == ["Aduanas asegura cocaina", None]


def test_anam_finds_a_yearly_listing_with_a_numeric_suffix() -> None:
    """ANAM replaced its 2026 listing with /comunicados-de-prensa-2026-2/ on 2026-12-12."""
    registry = Path(__file__).resolve().parents[2] / "data" / "reference" / "feeds.yaml"
    anam = next(f for f in load_feeds(registry) if f.slug == "anam")
    content = (
        b'<a href="/comunicados-de-prensa-2026-2/">2026</a>'
        b'<a href="https://www.anam.gob.mx/comunicados-prensa-2025/">2025</a>'
        b'<a href="/comunicados-de-prensa-2024/">2024</a>'
        b'<a href="/comunicado-de-prensa-147-2026/">release</a>'
    )
    years = news.yearly_listings(content, "https://www.anam.gob.mx/", anam.index_pattern or "")
    assert years == {
        2026: "https://www.anam.gob.mx/comunicados-de-prensa-2026-2/",
        2025: "https://www.anam.gob.mx/comunicados-prensa-2025/",
        2024: "https://www.anam.gob.mx/comunicados-de-prensa-2024/",
    }


def test_listing_keeps_only_named_query_values_and_reads_card_dates() -> None:
    """FGR names each release by its ``suri`` query value; the listing is ISO-8859-1."""
    content = (FIX / "fgr-listing.html").read_bytes()
    entries = news.parse_listing(
        content,
        "https://www.fgr.org.mx/es/FGR/Prensa",
        r"^/es/FGR/Prensa/_rid/61/_mod/story$",
        link_query=("suri",),
        encoding="ISO-8859-1",
    )
    story = "https://www.fgr.org.mx/es/FGR/Prensa/_rid/61/_mod/story?suri="
    assert [e.url for e in entries] == [
        story + "http%3A%2F%2Fwww.FGR.swb%23fgr_Boletin%3A90002",
        story + "http%3A%2F%2Fwww.FGR.swb%23fgr_Boletin%3A90001",
    ]  # one entry per release; the home, privacy and pagination links are left out
    assert entries[0].title == (
        "Comunicado FGR 902/26. "
        "FGR sintética obtiene vinculación a proceso contra una persona en Culiacán"
    )
    # A card gives the day only: stored as midnight UTC, which publication.py reads as a bare date.
    assert entries[0].published == dt.datetime(2026, 11, 20, tzinfo=dt.UTC)
    assert entries[1].published == dt.datetime(2026, 11, 19, tzinfo=dt.UTC)


def test_fgr_feed_points_at_the_fgr_site() -> None:
    registry = load_feeds(get_settings().reference_dir / "feeds.yaml")
    feed = next(f for f in registry if f.slug == "fgr" and f.status == "active")
    assert feed.domain == "www.fgr.org.mx"
    assert feed.link_query == ["suri"]
    assert re.search(feed.link_pattern or "", "/es/FGR/Prensa/_rid/61/_mod/story")


def test_upsert_stores_text_without_related_lines(session: Session) -> None:
    feed = next(f for f in feed_registry.active() if f.text == "full")
    feed_registry.sync_sources(session)
    session.flush()
    stored = upsert_document(
        session, source_id=source_id(session, feed.slug), feed=feed,
        url="https://example.org/related", title="T", summary=None, published=None, raw_path=None,
        text="Cuerpo sintético.\nTe puede interesar: Otro titular sintético",
    )  # fmt: skip
    assert session.get_one(Document, stored.id).original_text == "Cuerpo sintético."


# --------------------------------------------------------------------------- sitemaps

_NS = (
    'xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
    'xmlns:news="http://www.google.com/schemas/sitemap-news/0.9"'
)


def _news_url(loc: str, title: str, when: dt.datetime) -> str:
    return (
        f"<url><loc>{loc}</loc><news:news><news:publication_date>{when.isoformat()}"
        f"</news:publication_date><news:title>{title}</news:title></news:news></url>"
    )


def _sitemap_site() -> Site:
    """A synthetic outlet: an index with a fresh news sitemap and a stale section sitemap."""
    site = Site()
    now = dt.datetime.now(dt.UTC).replace(microsecond=0)
    host = "https://www.sm.example.org"
    index = (
        f'<?xml version="1.0"?><sitemapindex {_NS}>'
        f"<sitemap><loc>{host}/sitemaps/news.xml</loc><lastmod>{now.isoformat()}</lastmod></sitemap>"
        f"<sitemap><loc>{host}/sitemaps/sections.xml</loc><lastmod>2025-01-01T00:00:00Z</lastmod>"
        "</sitemap></sitemapindex>"
    )
    news_xml = (
        f'<?xml version="1.0"?><urlset {_NS}>'
        + _news_url(f"{host}/nacional/aseguran-drones-sinteticos", "Aseguran drones sintéticos",
                    now - dt.timedelta(hours=2))
        + _news_url(f"{host}/deportes/resultados", "Resultados de la jornada sintética",
                    now - dt.timedelta(hours=1))
        + _news_url(f"{host}/nacional/viejo-cartel-sintetico", "Cártel sintético, nota vieja",
                    now - dt.timedelta(days=5))
        + _news_url("https://www.sister.example.org/drones-sinteticos", "Drones sintéticos",
                    now - dt.timedelta(hours=3))
        + "</urlset>"
    )  # fmt: skip
    original = site.handler

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host != "www.sm.example.org" or req.url.path == "/robots.txt":
            return original(req)
        site.calls.append(str(req.url))
        body = {"/sitemaps/index.xml": index, "/sitemaps/news.xml": news_xml}.get(req.url.path)
        if body is not None:
            return httpx.Response(200, text=body, headers={"content-type": "application/xml"})
        return httpx.Response(
            200, content=(FIX / "article.html").read_bytes(), headers={"content-type": "text/html"}
        )

    site.handler = handler  # type: ignore[method-assign]
    return site


def test_sitemap_follows_fresh_children_and_keeps_recent_on_topic_entries(
    seeded: Session,
) -> None:
    """2026-12-03: outlets without RSS moved from GDELT (refused ~40% of runs) to their own
    news sitemaps."""
    site = _sitemap_site()
    _run(site, "test-sitemap")
    docs = _docs(seeded, "test-sitemap")
    assert [d.source_url for d in docs] == [
        "https://www.sm.example.org/nacional/aseguran-drones-sinteticos"
    ]
    assert not any("sections.xml" in c for c in site.calls)  # stale child never fetched
    assert not any("/deportes/" in c or "viejo" in c for c in site.calls)  # never fetched
    run = seeded.scalars(select(IngestRun).where(IngestRun.job == "news-test-sitemap")).one()
    assert (run.status, run.params["sitemap_listed"], run.params["sitemap_on_topic"]) == (
        "ok", 4, 1)  # fmt: skip
    assert not any("sister.example.org" in c for c in site.calls)  # another outlet's article
    assert run.params["until"]


def test_sitemap_parser_ignores_entities_and_reads_plain_sitemaps() -> None:
    hostile = (
        b'<?xml version="1.0"?><!DOCTYPE u [<!ENTITY x SYSTEM "file:///etc/passwd">]>'
        b'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        b"<url><loc>https://a.example.org/narco-&x;</loc></url>"
        b"<url><loc>https://a.example.org/nota-de-drones</loc>"
        b"<lastmod>2026-12-03T10:00:00-06:00</lastmod></url></urlset>"
    )
    children, entries = news.parse_sitemap(hostile)
    assert children == []
    assert all("root:" not in e.url for e in entries)
    plain = entries[-1]
    assert (plain.title, plain.published) == (
        None, dt.datetime(2026, 12, 3, 16, tzinfo=dt.UTC))  # fmt: skip
    assert news.on_topic(plain)  # "drones" in the URL slug


@pytest.mark.parametrize(
    ("title", "kept"),
    [
        ("Aseguran arsenal en Culiacán", True),
        ("Carteles mexicanos usan drones", True),
        ("Hallan fosa clandestina en Sonora", True),
        ("Águilas divide la doble cartelera", False),
        ("Aseguradoras alertan por costos", False),
        ("Seguros podrían desaparecer por costos", False),
    ],
)
def test_sitemap_topic_words(title: str, kept: bool) -> None:
    assert news.on_topic(news.Entry(url="https://a.example.org/n", title=title)) is kept


def test_an_article_redirecting_off_the_allowlist_is_skipped_not_the_feed(
    seeded: Session,
) -> None:
    site = _sitemap_site()
    inner = site.handler

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/nacional/aseguran-drones-sinteticos":
            return httpx.Response(
                301, headers={"location": "https://sister-site.unregistered.dev/x"}
            )
        return inner(req)

    site.handler = handler  # type: ignore[method-assign]
    _run(site, "test-sitemap")
    run = seeded.scalars(select(IngestRun).where(IngestRun.job == "news-test-sitemap")).one()
    assert run.status == "ok"
    assert run.params["blocked_off_allowlist"] == [
        "https://www.sm.example.org/nacional/aseguran-drones-sinteticos"
    ]
    assert not any("unregistered.dev" in c for c in site.calls)


def _yearly_paths(seeded: Session) -> set[str]:
    return {
        (d.source_url or "").removeprefix("https://yr.example.org")
        for d in _docs(seeded, "test-yearly")
    }


def test_yearly_listing_reads_the_newest_two_years(seeded: Session) -> None:
    """ANAM: the index links the current year; each year's page links the others."""
    site = Site()
    _run(site, "test-yearly")
    assert _yearly_paths(seeded) == {
        "/comunicado-de-prensa-139-2026/",
        "/comunicado119-2026/",
        "/comunicado_08_2025/",
    }  # the index's own featured link is not read; other hosts and listings are skipped
    assert not any("/comunicados-de-prensa-2024/" in c for c in site.calls)
    run = seeded.scalars(
        select(IngestRun).where(IngestRun.job == "news-test-yearly").order_by(IngestRun.id.desc())
    ).first()
    assert run is not None
    assert set(run.params["listings"]) == {"2026", "2025"}
    assert sum("/comunicado-de-prensa-139-2026/" in c for c in site.calls) == 1  # listed twice


def test_yearly_backfill_reads_every_year(seeded: Session) -> None:
    site = Site()
    with site.client() as client:
        news.run_news(["test-yearly"], client=client, all_years=True)
    assert "/comunicado-prensa-conjunto-84-2024/" in _yearly_paths(seeded)
    with pytest.raises(ValueError, match="needs FEED"):
        news.run_news(None, client=site.client(), all_years=True)


def test_index_pattern_needs_a_year_group() -> None:
    feed = load_feeds(FIX / "feeds.yaml")[0].model_dump()
    with pytest.raises(ValueError, match="one group"):
        feed_registry.Feed.model_validate(
            feed | {"discovery": "listing", "link_pattern": "^/a$", "index_pattern": "^/b/$"}
        )


def test_generic_link_text_is_not_a_title(seeded: Session) -> None:
    """ANAM's cards link "SEGUIR LEYENDO"; the article page's own title is used instead."""
    site = Site()
    _run(site, "test-yearly")
    titles = {d.title for d in _docs(seeded, "test-yearly")}
    assert "SEGUIR LEYENDO" not in titles
    assert None not in titles
