"""Topic search over GDELT and Marginalia (ADR 0010 §4, amendment 5).

The feeds in ``feeds.yaml`` follow outlets; topic search follows subjects. Each topic in
``data/reference/search_queries.yaml`` carries terms from the owner framework's search taxonomy
(owner judgment). A hit is handled by where it points:

- **A site with an active feed:** the article is fetched (robots.txt enforced) and stored under
  that feed's source, exactly as the feed would have stored it, then goes through the pipeline.
- **Any other site:** kept as a ``search_leads`` row (URL, title, snippet) and never fetched,
  because only registered hosts may be contacted (ADR 0008 §2). The owner reviews the sites
  (``python -m app.ingest.search leads``); registering one as a feed records its terms, and the
  next search run fetches that site's waiting leads.

GDELT is queried incrementally (since the last success) with every term as a quoted phrase;
Marginalia takes no operators, so each of its queries is a plain string and returns its top
results. The Marginalia key comes from Keychain (``MARGINALIA_API_KEY``) and is sent in the
``API-Key`` header, never in a URL, so it cannot reach a log line.

    python -m app.ingest search --provider gdelt [--topic energy]
    python -m app.ingest search --provider marginalia [--topic energy]
    python -m app.ingest.search leads [--all]         # sites waiting for review
    python -m app.ingest.search dismiss DOMAIN        # decline a site's leads
"""

from __future__ import annotations

import argparse
import datetime as dt
import logging
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, Field
from sqlalchemy import Boolean, func, literal_column, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.outbound import is_allowed
from app.core.secrets import get_secret
from app.db.models import SearchLead
from app.db.session import session_factory
from app.ingest import feeds as feed_registry
from app.ingest import news
from app.ingest.articles import known_keys, source_key
from app.ingest.feeds import Feed
from app.ingest.http import PoliteClient
from app.ingest.raw import write_raw
from app.ingest.runs import DeferredRun, RunContext, ingest_run, last_successful_params, source_id

log = logging.getLogger(__name__)

MARGINALIA_URL = "https://api2.marginalia-search.com/search"
MARGINALIA_KEY = "MARGINALIA_API_KEY"
MARGINALIA_COUNT = 25
MARGINALIA_MIN_INTERVAL = 10.0  # no published rate limit; one query every 10 s is gentle
GDELT_FIRST_LOOKBACK = dt.timedelta(days=90)  # GDELT DOC covers about three months
GDELT_MAX_RECORDS = 250
# GDELT refuses long OR lists ("Your query was too short or too long", 13 phrases, 2026-11-28),
# so a topic's terms go out a few at a time, every query over the same window.
GDELT_TERMS_PER_QUERY = 4
RAW_SOURCE = "search"


class SearchTopic(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    ir: int
    basis: str
    terms: list[str] = []  # GDELT phrases; a topic without terms is Marginalia-only
    proposed_terms: list[str] = []
    gdelt_scope: str = ""
    marginalia: list[str] = []

    def gdelt_queries(self, per_query: int = GDELT_TERMS_PER_QUERY) -> list[str]:
        terms = [*self.terms, *self.proposed_terms]
        out = []
        for i in range(0, len(terms), per_query):
            chunk = terms[i : i + per_query]
            phrases = " OR ".join(f'"{t}"' for t in chunk)
            out.append(
                f"({phrases}) {self.gdelt_scope}".strip()
                if len(chunk) > 1
                else f"{phrases} {self.gdelt_scope}".strip()
            )
        return out


class SearchFile(BaseModel):
    version: int = 1
    checked: dt.date
    topics: list[SearchTopic]


def queries_path() -> Path:
    return get_settings().reference_dir / "search_queries.yaml"


def load_topics(path: Path | None = None) -> list[SearchTopic]:
    raw = yaml.safe_load((path or queries_path()).read_text(encoding="utf-8"))
    return SearchFile.model_validate(raw).topics


@dataclass
class Hit:
    url: str
    title: str | None
    snippet: str | None
    published: dt.datetime | None
    query: str


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().removeprefix("www.")


# --------------------------------------------------------------------------- providers


def parse_gdelt(payload: dict[str, Any], query: str) -> list[Hit]:
    out = []
    for art in payload.get("articles") or []:
        url = art.get("url")
        if not url:
            continue
        seen = art.get("seendate")
        published = (
            dt.datetime.strptime(seen, "%Y%m%dT%H%M%SZ").replace(tzinfo=dt.UTC) if seen else None
        )
        out.append(
            Hit(url=url, title=art.get("title"), snippet=None, published=published, query=query)
        )
    return out


def parse_marginalia(payload: dict[str, Any], query: str) -> list[Hit]:
    return [
        Hit(
            url=r["url"],
            title=r.get("title") or None,
            snippet=r.get("description") or None,
            published=None,
            query=query,
        )
        for r in payload.get("results") or []
        if r.get("url")
    ]


def gdelt_hits(topic: SearchTopic, client: PoliteClient, run: RunContext) -> list[Hit]:
    """Hits since the last successful run (capped at news.GDELT_LOOKBACK; 90 days the first
    time). A 429 that the next run's window still covers defers the run instead of failing."""
    now = dt.datetime.now(dt.UTC).replace(microsecond=0)
    last = last_successful_params(run.job) or {}
    start = now - GDELT_FIRST_LOOKBACK
    if last.get("until"):
        until = dt.datetime.fromisoformat(last["until"])
        start = max(until - dt.timedelta(hours=1), now - news.GDELT_LOOKBACK)
    run.params["until"] = now.isoformat()
    hits: list[Hit] = []
    for i, query in enumerate(topic.gdelt_queries()):
        params = {
            "query": query,
            "mode": "ArtList",
            "format": "json",
            "maxrecords": str(GDELT_MAX_RECORDS),
            "sort": "DateDesc",
            "startdatetime": start.strftime("%Y%m%d%H%M%S"),
            "enddatetime": now.strftime("%Y%m%d%H%M%S"),
        }
        resp = client.get(news.GDELT_URL, params=params, crawl=False)
        if resp.status_code == 429 and (not last.get("until") or news._next_run_covers(last, now)):
            raise DeferredRun("GDELT 429 after retries; the next run's window covers this one")
        resp.raise_for_status()
        run.raw_paths.append(
            str(write_raw(RAW_SOURCE, run.id, f"gdelt-{i}.json", resp.content).path)
        )
        if not resp.content.strip():
            continue
        try:
            payload = resp.json()
        except ValueError:  # GDELT answers malformed queries with plain-text errors
            raise RuntimeError(f"GDELT returned non-JSON: {resp.text[:200]!r}") from None
        hits += parse_gdelt(payload, query)
    return hits


def marginalia_hits(topic: SearchTopic, client: PoliteClient, run: RunContext) -> list[Hit]:
    key = get_secret(MARGINALIA_KEY)
    if key is None:
        raise RuntimeError(
            f"{MARGINALIA_KEY} is not set; the owner stores it with "
            f"`uv run python -m app.core.secrets set {MARGINALIA_KEY}`"
        )
    headers = {"API-Key": key.get_secret_value()}
    hits: list[Hit] = []
    for i, query in enumerate(topic.marginalia):
        resp = client.get(
            MARGINALIA_URL,
            params={"query": query, "count": str(MARGINALIA_COUNT)},
            headers=headers,
            crawl=False,
        )
        if resp.status_code in (429, 503):  # rate limited: nothing is lost, the next run repeats
            raise DeferredRun(f"Marginalia HTTP {resp.status_code} after retries")
        resp.raise_for_status()
        run.raw_paths.append(
            str(write_raw(RAW_SOURCE, run.id, f"marginalia-{i}.json", resp.content).path)
        )
        hits += parse_marginalia(resp.json(), query)
    return hits


PROVIDERS = {"gdelt": gdelt_hits, "marginalia": marginalia_hits}


# --------------------------------------------------------------------------- routing


def feed_for(url: str, active: list[Feed]) -> Feed | None:
    """The active feed whose site the URL is on (the most specific domain; full-text feeds
    first), or None. Only allowlisted URLs ever match."""
    host = _host(url)
    if not host or not is_allowed(url):
        return None
    matches = [
        f
        for f in active
        if host == (d := f.domain.lower().removeprefix("www.")) or host.endswith("." + d)
    ]
    matches.sort(key=lambda f: (-len(f.domain), f.text != "full"))
    return matches[0] if matches else None


def _dismissed_domains(session: Session) -> set[str]:
    return set(
        session.scalars(
            select(SearchLead.domain).where(SearchLead.status == "dismissed").distinct()
        )
    )


def upsert_leads(session: Session, provider: str, topic: str, hits: list[Hit]) -> int:
    """Store hits on unregistered sites; a lead seen again only refreshes ``last_seen_at``.
    Returns the number of new leads."""
    dismissed = _dismissed_domains(session)
    new = 0
    for hit in hits:
        domain = _host(hit.url)
        base = insert(SearchLead).values(
            url_key=source_key(hit.url),
            url=hit.url,
            domain=domain,
            provider=provider,
            topic=topic,
            query=hit.query,
            title=hit.title,
            snippet=hit.snippet,
            published_at=hit.published,
            status="dismissed" if domain in dismissed else "new",
        )
        stmt = base.on_conflict_do_update(
            constraint="uq_search_leads_url_key",
            set_={
                "last_seen_at": func.now(),
                "title": func.coalesce(SearchLead.title, base.excluded.title),
                "snippet": func.coalesce(SearchLead.snippet, base.excluded.snippet),
                "updated_at": func.now(),
            },
        ).returning(literal_column("(xmax = 0)", Boolean))
        if session.execute(stmt).scalar():
            new += 1
    return new


def store_hits(
    feed: Feed, hits: list[Hit], client: PoliteClient, run: RunContext
) -> dict[str, int]:
    """Store hits on a registered site as that feed's documents. Returns url_key -> document
    id for every hit now stored (newly or before)."""
    with session_factory()() as session:
        sid = source_id(session, feed.slug)
        have = known_keys(session, sid, [source_key(h.url) for h in hits])
    stored: dict[str, int] = {}
    for hit in hits:
        key = source_key(hit.url)
        if key in have:
            run.params["already_stored"] = run.params.get("already_stored", 0) + 1
            continue
        entry = news.Entry(url=hit.url, title=hit.title, published=hit.published)
        result, _ = news.store_entry(feed, sid, entry, client, run, page_dates=True)
        stored[key] = result.id
        if result.inserted:
            run.inserted += 1
        else:
            run.updated += 1
    return stored


def fetch_waiting_leads(client: PoliteClient, run: RunContext) -> int:
    """Leads on sites registered since they were found: fetch them now."""
    active = feed_registry.active()
    with session_factory()() as session:
        waiting = list(session.scalars(select(SearchLead).where(SearchLead.status == "new")))
    by_feed: dict[str, tuple[Feed, list[tuple[int, Hit]]]] = {}
    for lead in waiting:
        feed = feed_for(lead.url, active)
        if feed is None:
            continue
        hit = Hit(lead.url, lead.title, lead.snippet, lead.published_at, lead.query)
        by_feed.setdefault(feed.slug, (feed, []))[1].append((lead.id, hit))
    fetched = 0
    for feed, pairs in by_feed.values():
        stored = store_hits(feed, [h for _, h in pairs], client, run)
        with session_factory()() as session, session.begin():
            for lead_id, hit in pairs:
                doc_id = stored.get(source_key(hit.url))
                session.execute(
                    update(SearchLead)
                    .where(SearchLead.id == lead_id)
                    .values(status="fetched", document_id=doc_id)
                )
                fetched += 1
    return fetched


def route(
    provider: str, topic: str, hits: list[Hit], client: PoliteClient, run: RunContext
) -> None:
    active = feed_registry.active()
    by_feed: dict[str, tuple[Feed, list[Hit]]] = {}
    leads: list[Hit] = []
    seen: set[str] = set()
    for hit in hits:
        key = source_key(hit.url)
        if key in seen:  # the same URL from two queries
            continue
        seen.add(key)
        feed = feed_for(hit.url, active)
        if feed is None:
            leads.append(hit)
        else:
            by_feed.setdefault(feed.slug, (feed, []))[1].append(hit)
    for feed, feed_hits in by_feed.values():
        store_hits(feed, feed_hits, client, run)
    with session_factory()() as session, session.begin():
        new_leads = upsert_leads(session, provider, topic, leads)
    run.params |= {
        "hits": len(seen),
        "on_registered_sites": sum(len(h) for _, h in by_feed.values()),
        "leads": len(leads),
        "new_leads": new_leads,
    }


# --------------------------------------------------------------------------- runs


def search_topic(provider: str, topic: SearchTopic, client: PoliteClient) -> RunContext:
    job = f"search-{provider}-{topic.slug}"
    with ingest_run(job, params={"provider": provider, "topic": topic.slug}) as run:
        hits = PROVIDERS[provider](topic, client, run)
        route(provider, topic.slug, hits, client, run)
        run.params["fetched_waiting_leads"] = fetch_waiting_leads(client, run)
    return run


def run_search(
    provider: str, topics: list[str] | None = None, client: PoliteClient | None = None
) -> int:
    """One run per topic. Returns 1 if every topic failed."""
    if provider not in PROVIDERS:
        raise ValueError(f"unknown provider {provider!r}; one of {sorted(PROVIDERS)}")
    chosen = [t for t in load_topics() if not topics or t.slug in topics]
    if topics and len(chosen) != len(set(topics)):
        raise ValueError(f"unknown topic(s): {sorted(set(topics) - {t.slug for t in chosen})}")
    if provider == "marginalia":
        chosen = [t for t in chosen if t.marginalia]
    else:
        chosen = [t for t in chosen if t.gdelt_queries()]
    with session_factory()() as session, session.begin():
        feed_registry.sync_sources(session)
    owns = client is None
    client = client or (
        PoliteClient(
            min_interval=news.GDELT_MIN_INTERVAL,
            timeout=60,
            backoff_initial=news.GDELT_BACKOFF_INITIAL,
        )
        if provider == "gdelt"
        else PoliteClient(min_interval=MARGINALIA_MIN_INTERVAL, timeout=30)
    )
    failures = 0
    try:
        for topic in chosen:
            try:
                search_topic(provider, topic, client)
            except Exception:
                failures += 1
                log.exception(
                    "%s search for %s failed (recorded in ingest_runs)", provider, topic.slug
                )
    finally:
        if owns:
            client.close()
    return 1 if chosen and failures == len(chosen) else 0


# --------------------------------------------------------------------------- owner review


def _feed_domains() -> frozenset[str]:
    return frozenset(f.domain.lower().removeprefix("www.") for f in feed_registry.load_feeds())


def lead_summary(session: Session, *, include_all: bool = False) -> list[dict[str, Any]]:
    """Sites with leads, most leads first: what the owner reviews before registering a feed."""
    stmt = select(
        SearchLead.domain,
        func.count(),
        func.max(SearchLead.last_seen_at),
        func.array_agg(SearchLead.title),
        func.array_agg(func.distinct(SearchLead.status)),
    ).group_by(SearchLead.domain)
    if not include_all:
        stmt = stmt.where(SearchLead.status == "new")
    rows = session.execute(stmt.order_by(func.count().desc(), SearchLead.domain)).all()
    return [
        {
            "domain": domain,
            "leads": n,
            "last_seen": last,
            "titles": [t for t in titles if t][:3],
            "statuses": sorted(statuses),
            "registered_feed": domain in _feed_domains(),
        }
        for domain, n, last, titles, statuses in rows
    ]


def dismiss(session: Session, domain: str) -> int:
    result = session.execute(
        update(SearchLead)
        .where(SearchLead.domain == domain.lower().removeprefix("www."), SearchLead.status == "new")
        .values(status="dismissed", updated_at=func.now())
    )
    return int(getattr(result, "rowcount", 0) or 0)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.ingest.search", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    leads = sub.add_parser("leads", help="sites with leads waiting for review")
    leads.add_argument("--all", action="store_true", help="include fetched and dismissed leads")
    drop = sub.add_parser("dismiss", help="decline a site's waiting leads")
    drop.add_argument("domain")
    args = parser.parse_args(argv)
    with session_factory()() as session, session.begin():
        if args.command == "dismiss":
            print(f"dismissed {dismiss(session, args.domain)} lead(s) on {args.domain}")
            return 0
        rows = lead_summary(session, include_all=args.all)
    if not rows:
        print("no leads waiting")
    for row in rows:
        flag = "  (has a feed)" if row["registered_feed"] else ""
        print(f"{row['leads']:4d}  {row['domain']}{flag}  last seen {row['last_seen']:%Y-%m-%d}")
        for title in row["titles"]:
            print(f"        - {title[:110]}")
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    sys.exit(main())
