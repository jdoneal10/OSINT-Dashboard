"""News / press-release ingester driven by ``feeds.yaml`` (ADR 0004).

Discovery per feed: RSS (``feedparser``), an HTML listing page (``link_pattern``), the
outlet's own sitemap (listed in its robots.txt), or GDELT DOC 2.0 queries restricted to the
feed's domain. Articles land in ``documents`` with
``pipeline_status='new'`` for the enrichment pipeline. Each feed is its own ``ingest_runs``
row (job ``news-<slug>``), so one failing outlet never blocks the rest.

    python -m app.ingest news                 # every active feed
    python -m app.ingest news --feed doj      # one feed
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

import feedparser
from lxml import etree
from lxml import html as lxml_html

from app.core.outbound import OutboundBlockedError
from app.db.models import Alert
from app.db.session import session_factory
from app.ingest import feeds as feed_registry
from app.ingest.articles import (
    UpsertResult,
    fetch_article,
    html_to_text,
    known_keys,
    source_key,
    store_raw_html,
    upsert_document,
)
from app.ingest.feeds import Feed
from app.ingest.http import PoliteClient
from app.ingest.publication import page_time, stated_time
from app.ingest.raw import write_raw
from app.ingest.runs import (
    DeferredRun,
    RunContext,
    ingest_run,
    last_successful_params,
    misses_since_success,
    source_id,
)

log = logging.getLogger(__name__)

GDELT_URL = "https://api.gdeltproject.org/api/v2/doc/doc"
MEXICO_CITY = ZoneInfo("America/Mexico_City")
GDELT_MIN_INTERVAL = 20.0  # GDELT asks for one request per 5 s; it still answered 429 at ~15 s
# GDELT's 429s outlast short retries (observed 2026-11-12/13): wait 30 s, 1, 2, then 4 min.
GDELT_BACKOFF_INITIAL = 30.0
GDELT_LOOKBACK = dt.timedelta(days=3)  # first run / gap cap
# The worker queries GDELT every 6 hours; a refused run is deferred (not an error) while the
# next run's window would still reach back to the last success, or when the feed has never
# succeeded (its window is always the full lookback). GDELT refuses even a first request after
# hours of quiet (checked 2026-11-24), so the retries, not slower requests, are what get through.
GDELT_SCHEDULE_INTERVAL = dt.timedelta(hours=6)
# Alert once a feed has missed this many runs in a row (owner decision 2026-11-15).
STALL_ALERT_MISSES = 2
# Spanish + English terms for organized-crime reporting; the local relevance filter refines.
GDELT_TERMS = (
    '(cártel OR cartel OR narco OR narcotráfico OR "crimen organizado" OR sicarios OR '
    'fentanilo OR fentanyl OR decomiso OR aseguramiento OR huachicol OR "fosa clandestina" '
    'OR homicidios OR "Guardia Nacional" OR trafficking)'
)
MAX_ENTRIES_PER_RUN = 200
# Sitemap discovery (2026-12-03): outlets without RSS publish news sitemaps, listed in their
# robots.txt. GDELT refused about 40% of runs for these outlets, so they moved to their own
# sitemaps. A sitemap lists everything the outlet publishes, so entries are kept only when
# their title or URL slug carries a topic word (the GDELT terms, plus drones and violence
# words titles use); the local relevance filter still decides after the fetch.
SITEMAP_LOOKBACK = dt.timedelta(days=2)
SITEMAP_MAX_CHILDREN = 5
SITEMAP_TOPIC = re.compile(
    r"(?i)\b(?:c[aá]rtel(?:es)?\b|carteles\b|narco|crimen organizado|delincuencia organizada|"
    r"sicari|fentan|metanfetamin|coca[ií]na|decomis|asegura(?:n|ron|do|da|dos|das|miento)\b|"
    r"huachicol|toma clandestina|fosas? clandestinas?|homicid|asesin|balacera|enfrentamiento|"
    r"emboscada|guardia nacional|sedena|semar|ej[eé]rcito|traffick|tr[aá]fico|contrabando|"
    r"drones?\b|dron\b|uav|explosiv|extorsi|secuestr|desaparecid|desaparici|cjng|chapitos|"
    r"mayos\b|migrante|frontera)"
)
_SM = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
_NEWS = "{http://www.google.com/schemas/sitemap-news/0.9}"
_XML = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)
# Some feeds put only a teaser in content:encoded; below this, fetch the article page instead.
MIN_FEED_TEXT_CHARS = 800
# Yearly listings read on a normal run: the newest two, so releases from late December are
# still picked up after a new year's page appears.
RECENT_YEARS = 2


@dataclass
class Entry:
    url: str
    title: str | None = None
    summary: str | None = None
    content_html: str | None = None
    published: dt.datetime | None = None


# --------------------------------------------------------------------------- discovery


def _struct_time(value: Any) -> dt.datetime | None:
    if not value:
        return None
    year, month, day, hour, minute, second = value[:6]
    return dt.datetime(year, month, day, hour, minute, second, tzinfo=dt.UTC)


def parse_rss(content: bytes) -> list[Entry]:
    parsed = feedparser.parse(content)
    out = []
    for e in parsed.entries:
        link = e.get("link")
        if not link:
            continue
        content_html = e["content"][0].get("value") if e.get("content") else None
        out.append(
            Entry(
                url=link,
                title=e.get("title"),
                summary=html_to_text(e.get("summary", "")) or None,
                content_html=content_html,
                published=_struct_time(e.get("published_parsed") or e.get("updated_parsed")),
            )
        )
    return out


def _iso(value: str | None) -> dt.datetime | None:
    if not value:
        return None
    try:
        when = dt.datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    return when if when.tzinfo else when.replace(tzinfo=dt.UTC)


def parse_sitemap(content: bytes) -> tuple[list[tuple[str, dt.datetime | None]], list[Entry]]:
    """A sitemap index's children (location, last modified), or a sitemap's entries.

    News sitemaps give the title and publication time; plain ones only the last-modified
    time, which then stands in for the publication time until the page is read.
    """
    root = etree.fromstring(content, parser=_XML)
    if etree.QName(root).localname == "sitemapindex":
        children = [
            (loc.strip(), _iso(el.findtext(f"{_SM}lastmod")))
            for el in root.iter(f"{_SM}sitemap")
            if (loc := el.findtext(f"{_SM}loc"))
        ]
        return children, []
    entries = []
    for el in root.iter(f"{_SM}url"):
        loc = el.findtext(f"{_SM}loc")
        if not loc:
            continue
        published = _iso(el.findtext(f".//{_NEWS}publication_date")) or _iso(
            el.findtext(f"{_SM}lastmod")
        )
        title = el.findtext(f".//{_NEWS}title")
        entries.append(Entry(url=loc.strip(), title=title.strip() if title else None,
                             published=published))  # fmt: skip
    return [], entries


def on_topic(entry: Entry) -> bool:
    """A topic word in the title or the URL slug (hyphens read as spaces)."""
    slug = urlsplit(entry.url).path.replace("-", " ").replace("_", " ")
    return bool(SITEMAP_TOPIC.search(f"{entry.title or ''} {slug}"))


def _own_article(url: str, domain: str) -> bool:
    """The outlet's own host or a subdomain of it (Infodefensa's sitemap also lists its
    sister site, which is not a registered feed)."""
    host = (urlsplit(url).hostname or "").lower().removeprefix("www.")
    bare = domain.lower().removeprefix("www.")
    return host == bare or host.endswith("." + bare)


def sitemap_entries(
    entries: list[Entry], start: dt.datetime, domain: str | None = None
) -> list[Entry]:
    """Entries since ``start`` (undated ones kept) that are on topic and, given ``domain``,
    the outlet's own; newest first, once each."""
    seen: dict[str, Entry] = {}
    for e in entries:
        if domain and not _own_article(e.url, domain):
            continue
        if (e.published is None or e.published >= start) and on_topic(e):
            seen.setdefault(e.url, e)
    oldest = dt.datetime.min.replace(tzinfo=dt.UTC)
    return sorted(seen.values(), key=lambda e: e.published or oldest, reverse=True)


# gob.mx archive listings answer with JavaScript (text/javascript): the article markup sits
# in escaped string literals passed to ``$("#prensa").append("...")``. Such literals are read
# wherever they appear, in a script response or an inline <script>.
_JS_APPEND = re.compile(r'\.append\(\s*"((?:[^"\\]|\\.)*)"\s*\)', re.S)


def _script_fragments(text: str) -> list[Any]:
    """HTML fragments that scripts build with ``.append("...")`` string literals."""
    out = []
    for literal in _JS_APPEND.findall(text):
        try:
            markup = json.loads(f'"{literal}"')
        except ValueError:
            continue
        if "<a" in markup:
            out.append(lxml_html.fragment_fromstring(markup, create_parent="div"))
    return out


# Link texts that name no article ("read more" buttons beside a card's heading).
_GENERIC_LINK = re.compile(
    r"^(seguir leyendo|leer m[aá]s|ver m[aá]s|read more|continue reading|more)\W*$", re.IGNORECASE
)


def parse_listing(
    content: bytes,
    base_url: str,
    link_pattern: str,
    *,
    link_query: tuple[str, ...] | list[str] = (),
    encoding: str | None = None,
) -> list[Entry]:
    """Article links on a listing page.

    ``link_query`` names the query values that identify an article (FGR's ``suri``); links
    without them are skipped and every other value is dropped, so one article is one entry.
    ``encoding`` is the charset the server declared; it wins over the page's own meta tag.
    """
    pattern = re.compile(link_pattern)
    host = urlsplit(base_url).netloc.lower()
    text = content.decode(encoding or "utf-8", errors="replace")
    fragments = _script_fragments(text) if ".append(" in text else []
    roots = [*fragments] if fragments and not text.lstrip().startswith("<") else []
    if not roots:
        roots = [lxml_html.fromstring(text if encoding else content), *fragments]
    seen: dict[str, Entry] = {}
    for root in roots:
        for a in root.iter("a"):
            href = a.get("href")
            if not href:
                continue
            url = urljoin(base_url, href)
            parts = urlsplit(url)
            # Only the agency's own articles: same host, matching path.
            if parts.netloc.lower() != host or not pattern.search(parts.path):
                continue
            if link_query:
                kept = [(k, v) for k, v in parse_qsl(parts.query) if k in link_query]
                if not kept:
                    continue
                url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(kept), ""))
            # A "Seguir leyendo" button (ANAM) names no article: the next candidate, or the
            # page's own title, is used instead.
            candidates = (_card_title(a), a.get("aria-label"), " ".join(a.text_content().split()))
            title = next((c for c in candidates if c and not _GENERIC_LINK.match(c)), None)
            known = seen.get(url)
            if known is None:
                seen[url] = Entry(url=url, title=title, published=_listed_time(a))
            elif known.title is None and title:
                # A card's image link comes first and carries no text; keep its titled twin.
                published = _listed_time(a) or known.published
                seen[url] = Entry(url=url, title=title, published=published)
    return list(seen.values())


def yearly_listings(content: bytes, base_url: str, index_pattern: str) -> dict[int, str]:
    """Year -> listing URL for same-host links whose path matches ``index_pattern``."""
    pattern = re.compile(index_pattern)
    host = urlsplit(base_url).netloc.lower()
    out: dict[int, str] = {}
    for a in lxml_html.fromstring(content).iter("a"):
        href = a.get("href")
        if not href:
            continue
        parts = urlsplit(urljoin(base_url, href))
        m = pattern.search(parts.path)
        if parts.netloc.lower() == host and m:
            out.setdefault(
                int(m.group(1)), urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
            )
    return out


def _fetch_listing(
    feed: Feed, client: PoliteClient, run: RunContext, url: str, name: str
) -> tuple[bytes, list[Entry]]:
    resp = client.get(url)
    resp.raise_for_status()
    run.raw_paths.append(str(write_raw(feed.slug, run.id, name, resp.content).path))
    entries = parse_listing(
        resp.content,
        url,
        feed.link_pattern or "",
        link_query=feed.link_query,
        encoding=_declared_charset(resp.headers.get("content-type", "")),
    )
    return resp.content, entries


def _discover_yearly(
    feed: Feed, client: PoliteClient, run: RunContext, *, all_years: bool
) -> list[Entry]:
    """Listings split by year: find the yearly pages from the index page and the newest
    listing (each year's page links the others), then read the newest ``RECENT_YEARS`` of
    them, or every year for a backfill. Newest year first."""
    index = client.get(str(feed.url))
    index.raise_for_status()
    run.raw_paths.append(str(write_raw(feed.slug, run.id, "index.html", index.content).path))
    pattern = feed.index_pattern or ""
    years = yearly_listings(index.content, str(feed.url), pattern)
    if not years:
        raise RuntimeError(f"{feed.slug}: no yearly listing linked from {feed.url}")
    newest = max(years)
    content, entries = _fetch_listing(feed, client, run, years[newest], f"listing-{newest}.html")
    years = {**yearly_listings(content, years[newest], pattern), **years}
    wanted = sorted(years, reverse=True)
    if not all_years:
        wanted = wanted[:RECENT_YEARS]
    for year in wanted[1:]:
        entries += _fetch_listing(feed, client, run, years[year], f"listing-{year}.html")[1]
    run.params["listings"] = {str(y): years[y] for y in wanted}
    seen: dict[str, Entry] = {}
    for entry in entries:
        seen.setdefault(entry.url, entry)
    return list(seen.values())


def _declared_charset(content_type: str) -> str | None:
    m = re.search(r"charset=([\w-]+)", content_type, re.I)
    return m.group(1) if m else None


def _card_title(a: Any) -> str | None:
    """FGR cards: ``span.numBoletin`` and ``span.titBoletin`` -> "Comunicado FGR 1/26. Headline"."""

    def span(cls: str) -> str:
        el = a.find(f".//span[@class='{cls}']")
        return " ".join(el.text_content().split()) if el is not None else ""

    headline = span("titBoletin")
    if not headline:
        return None
    number = span("numBoletin")
    return f"{number}. {headline}" if number else headline


_MONTHS = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7,
    "agosto": 8, "septiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12,
}  # fmt: skip
_SPANISH_DAY = re.compile(r"(\d{1,2})\s+de\s+([a-záéíóú]+)\s+(?:de\s+|del\s+)?(\d{4})", re.I)


def _card_day(a: Any) -> dt.datetime | None:
    """``<span class="fecha">22 de noviembre de 2026</span>`` in the link's card (FGR).

    The card gives the day only, so it is stored as midnight UTC, which
    ``app.ingest.publication`` reads as a bare date rather than converting it."""
    for el in (a, *a.iterancestors()):
        stamp = el.find(".//span[@class='fecha']")
        if stamp is None:
            continue
        m = _SPANISH_DAY.search(stamp.text_content())
        month = _MONTHS.get(m.group(2).lower()) if m else None
        if not m or not month:
            return None
        try:
            return dt.datetime(int(m.group(3)), month, int(m.group(1)), tzinfo=dt.UTC)
        except ValueError:
            return None
    return None


def _listed_time(a: Any) -> dt.datetime | None:
    """``<time datetime="YYYY-MM-DD HH:MM:SS">`` in the link's ``<article>`` card (gob.mx
    listings; Mexico City time, UTC-6 with no daylight saving since 2022)."""
    card = next((el for el in a.iterancestors() if el.tag == "article"), None)
    stamp = card.find(".//time") if card is not None else None
    raw = stamp.get("datetime") if stamp is not None else None
    if not raw:
        return _card_day(a)
    try:
        naive = dt.datetime.fromisoformat(raw)
    except ValueError:
        return None
    if naive.tzinfo is not None:
        return naive.astimezone(dt.UTC)
    return naive.replace(tzinfo=MEXICO_CITY).astimezone(dt.UTC)


def parse_gdelt(payload: dict[str, Any], domain: str) -> list[Entry]:
    out = []
    bare = domain.removeprefix("www.")
    for art in payload.get("articles") or []:
        url = art.get("url")
        if not url or urlsplit(url).netloc.removeprefix("www.") != bare:
            continue  # GDELT domain matching is loose; keep only the registered domain
        seen = art.get("seendate")
        published = (
            dt.datetime.strptime(seen, "%Y%m%dT%H%M%SZ").replace(tzinfo=dt.UTC) if seen else None
        )
        out.append(Entry(url=url, title=art.get("title"), published=published))
    return out


def gdelt_params(domain: str, start: dt.datetime, end: dt.datetime) -> dict[str, str]:
    return {
        "query": f"{GDELT_TERMS} domain:{domain.removeprefix('www.')}",
        "mode": "ArtList",
        "format": "json",
        "maxrecords": "250",
        "sort": "DateDesc",
        "startdatetime": start.strftime("%Y%m%d%H%M%S"),
        "enddatetime": end.strftime("%Y%m%d%H%M%S"),
    }


def discover(
    feed: Feed,
    client: PoliteClient,
    gdelt_client: PoliteClient,
    run: RunContext,
    *,
    all_years: bool = False,
) -> list[Entry]:
    if feed.discovery == "rss":
        resp = client.get(str(feed.url))
        resp.raise_for_status()
        run.raw_paths.append(str(write_raw(feed.slug, run.id, "feed.xml", resp.content).path))
        return parse_rss(resp.content)
    if feed.discovery == "listing" and feed.index_pattern:
        return _discover_yearly(feed, client, run, all_years=all_years)
    if feed.discovery == "listing":
        resp = client.get(str(feed.url))
        resp.raise_for_status()
        run.raw_paths.append(str(write_raw(feed.slug, run.id, "listing.html", resp.content).path))
        return parse_listing(
            resp.content,
            str(feed.url),
            feed.link_pattern or "",
            link_query=feed.link_query,
            encoding=_declared_charset(resp.headers.get("content-type", "")),
        )
    if feed.discovery == "sitemap":
        return _discover_sitemap(feed, client, run)
    # gdelt: from the last successful run's end (capped), to now
    now = dt.datetime.now(dt.UTC).replace(microsecond=0)
    last = last_successful_params(f"news-{feed.slug}") or {}
    start = now - GDELT_LOOKBACK
    if last.get("until"):
        start = max(start, dt.datetime.fromisoformat(last["until"]) - dt.timedelta(hours=1))
    run.params["until"] = now.isoformat()
    resp = gdelt_client.get(GDELT_URL, params=gdelt_params(feed.domain, start, now), crawl=False)
    if resp.status_code == 429 and not last.get("until"):
        # Never succeeded: every run queries the full lookback, so a refusal loses nothing.
        raise DeferredRun(
            "GDELT 429 after retries; no earlier success, next run queries the lookback"
        )
    if resp.status_code == 429 and _next_run_covers(last, now):
        raise DeferredRun(
            f"GDELT 429 after retries; next run resumes from {last['until']} (within lookback)"
        )
    resp.raise_for_status()
    run.raw_paths.append(str(write_raw(feed.slug, run.id, "gdelt.json", resp.content).path))
    if not resp.content.strip():
        return []
    try:
        payload = resp.json()
    except ValueError:  # GDELT answers malformed queries with plain-text errors
        raise RuntimeError(f"GDELT returned non-JSON: {resp.text[:200]!r}") from None
    return parse_gdelt(payload, feed.domain)


def _next_run_covers(last: dict[str, Any], now: dt.datetime) -> bool:
    """True if the next scheduled run would still reach back to the last success."""
    until = last.get("until")
    if not until:
        return False
    gap = now + GDELT_SCHEDULE_INTERVAL - dt.datetime.fromisoformat(until)
    return gap <= GDELT_LOOKBACK


def _alert_if_stalled(feed: Feed) -> None:
    """One alert per streak, when a feed reaches ``STALL_ALERT_MISSES`` deferred or failed
    runs in a row."""
    job = f"news-{feed.slug}"
    misses = misses_since_success(job)
    if misses != STALL_ALERT_MISSES:
        return
    with session_factory()() as session, session.begin():
        session.add(
            Alert(
                rule="feed_stalled",
                severity=1,
                summary=(
                    f"{feed.name} ({job}) has missed {misses} runs in a row. For GDELT feeds "
                    "no articles are lost while the lookback covers the gap; check the run "
                    "errors if it continues."
                ),
                linked_records={"job": job, "misses": misses},
            )
        )
    log.warning("feed %s stalled: %d misses in a row", feed.slug, misses)


# --------------------------------------------------------------------------- ingest


def store_entry(
    feed: Feed,
    sid: int,
    entry: Entry,
    client: PoliteClient,
    run: RunContext,
    *,
    page_dates: bool,
) -> tuple[UpsertResult, bool]:
    """Store one discovered article under ``feed``'s source, fetching the page when the feed
    keeps full text and the entry has too little. ``page_dates`` prefers the page's own
    publication time over the discovery time (GDELT's seen date). Returns the upsert result
    and whether a page was fetched."""
    text, raw_path = None, None
    title, published = entry.title, entry.published
    fetched = False
    if feed.text == "full":
        if entry.content_html:
            text = html_to_text(entry.content_html) or None
        if not text or len(text) < MIN_FEED_TEXT_CHARS:
            article = fetch_article(client, entry.url)
            if article is not None and article.text:
                fetched = True
                raw_path = store_raw_html(feed.slug, run.id, entry.url, article.html)
                text = article.text
                title = title or article.title
                page = article.html.decode("utf-8", errors="replace")
                if published is None:
                    # The listing gave no time: the page's own metadata comes before the
                    # text extractor's guess (Noroeste's 2026-12 pages read as the 1st).
                    published = stated_time(page) or article.published
                elif page_dates:
                    published = page_time(page, published)
    with session_factory()() as session, session.begin():
        result = upsert_document(
            session,
            source_id=sid,
            feed=feed,
            url=entry.url,
            title=title,
            summary=entry.summary,
            text=text,
            published=published,
            raw_path=raw_path,
        )
    return result, fetched


def _discover_sitemap(feed: Feed, client: PoliteClient, run: RunContext) -> list[Entry]:
    """From the last successful run's end (less an hour, capped at the lookback) to now. A
    sitemap index is followed to its recently changed children only."""
    now = dt.datetime.now(dt.UTC).replace(microsecond=0)
    last = last_successful_params(f"news-{feed.slug}") or {}
    start = now - SITEMAP_LOOKBACK
    if last.get("until"):
        start = max(start, dt.datetime.fromisoformat(last["until"]) - dt.timedelta(hours=1))
    run.params["until"] = now.isoformat()
    resp = client.get(str(feed.url))
    resp.raise_for_status()
    run.raw_paths.append(str(write_raw(feed.slug, run.id, "sitemap.xml", resp.content).path))
    children, entries = parse_sitemap(resp.content)
    recent = [loc for loc, modified in children if modified is None or modified >= start]
    for i, loc in enumerate(recent[:SITEMAP_MAX_CHILDREN]):
        child = client.get(loc)
        child.raise_for_status()
        snap = write_raw(feed.slug, run.id, f"sitemap-{i + 1}.xml", child.content)
        run.raw_paths.append(str(snap.path))
        entries += parse_sitemap(child.content)[1]
    kept = sitemap_entries(entries, start, feed.domain)
    run.params |= {"sitemap_listed": len(entries), "sitemap_on_topic": len(kept)}
    return kept


def ingest_feed(
    feed: Feed,
    client: PoliteClient,
    gdelt_client: PoliteClient | None = None,
    *,
    all_years: bool = False,
) -> RunContext:
    """One feed run. ``all_years`` (a backfill of a yearly listing) reads every year's page
    and lifts the per-run entry cap."""
    gdelt_client = gdelt_client or client
    params = {"feed": feed.slug, **({"all_years": True} if all_years else {})}
    with ingest_run(f"news-{feed.slug}", source_slug=feed.slug, params=params) as run:
        entries = discover(feed, client, gdelt_client, run, all_years=all_years)
        if not all_years:
            entries = entries[:MAX_ENTRIES_PER_RUN]
        run.params["discovered"] = len(entries)
        with session_factory()() as session:
            sid = source_id(session, feed.slug)
            have = known_keys(session, sid, [source_key(e.url) for e in entries])
        fetched = skipped = 0
        blocked: list[str] = []
        for entry in entries:
            if source_key(entry.url) in have:
                skipped += 1
                continue
            try:
                result, page = store_entry(
                    feed, sid, entry, client, run, page_dates=feed.discovery in ("gdelt", "sitemap")
                )
            except OutboundBlockedError as exc:
                # One article that redirects off the allowlist (Infodefensa to its sister site,
                # 2026-12-03) is skipped, not the whole feed. The allowlist still holds.
                log.warning("feed %s: %s skipped: %s", feed.slug, entry.url, exc)
                blocked.append(entry.url)
                continue
            fetched += page
            if result.inserted:
                run.inserted += 1
            else:
                run.updated += 1
        run.params |= {"fetched_pages": fetched, "already_stored": skipped}
        if blocked:
            run.params["blocked_off_allowlist"] = blocked[:20]
    return run


def run_news(
    slugs: list[str] | None = None,
    client: PoliteClient | None = None,
    *,
    all_years: bool = False,
) -> int:
    """``all_years`` backfills feeds with yearly listings; it needs named feeds."""
    if all_years and not slugs:
        raise ValueError("a backfill of every year needs FEED=<slug>")
    feeds = [f for f in feed_registry.active() if not slugs or f.slug in slugs]
    if slugs and len(feeds) != len(set(slugs)):
        known = {f.slug for f in feed_registry.load_feeds()}
        raise ValueError(
            f"unknown or inactive feed(s): {sorted(set(slugs) - {f.slug for f in feeds})}"
            f"; registered: {sorted(known)}"
        )
    with session_factory()() as session, session.begin():
        feed_registry.sync_sources(session)
    owns = client is None
    client = client or PoliteClient(min_interval=1.0, timeout=30)
    gdelt_client = (
        client
        if not owns
        else PoliteClient(
            min_interval=GDELT_MIN_INTERVAL, timeout=60, backoff_initial=GDELT_BACKOFF_INITIAL
        )
    )
    failures = 0
    try:
        for feed in feeds:
            try:
                ingest_feed(feed, client, gdelt_client, all_years=all_years)
            except Exception:
                failures += 1
                log.exception("feed %s failed (recorded in ingest_runs)", feed.slug)
            try:
                _alert_if_stalled(feed)
            except Exception:
                log.exception("stall check for feed %s failed", feed.slug)
    finally:
        if owns:
            client.close()
            gdelt_client.close()
    return 1 if failures == len(feeds) and feeds else 0
