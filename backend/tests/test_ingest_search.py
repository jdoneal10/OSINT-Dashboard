"""Topic search (ADR 0010 amendment 5): hits on registered sites are stored as documents,
hits elsewhere become leads and are never fetched, and the Marginalia key stays out of URLs.
Responses are synthetic; see tests/fixtures/search/README.md."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Document, IngestRun, SearchLead, Source
from app.ingest import feeds as feed_registry
from app.ingest import search
from app.ingest.http import PoliteClient

FIX = Path(__file__).parent / "fixtures" / "search"
NEWS = Path(__file__).parent / "fixtures" / "news"
KEY = "synthetic-marginalia-key"


@pytest.fixture(autouse=True)
def _registry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(feed_registry, "feeds_path", lambda: NEWS / "feeds.yaml")
    monkeypatch.setattr(search, "queries_path", lambda: FIX / "search_queries.yaml")
    monkeypatch.setattr(search, "get_secret", lambda _name: SecretStr(KEY))


class Web:
    """GDELT, Marginalia, and one registered outlet; any other host fails the test."""

    def __init__(self, marginalia_status: int = 200) -> None:
        self.requests: list[httpx.Request] = []
        self.marginalia_status = marginalia_status

    def handler(self, req: httpx.Request) -> httpx.Response:
        self.requests.append(req)
        host, path = req.url.host, req.url.path
        if path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /\n")
        if host == "api.gdeltproject.org":
            return httpx.Response(200, content=(FIX / "gdelt.json").read_bytes())
        if host == "api2.marginalia-search.com":
            if self.marginalia_status != 200:
                return httpx.Response(self.marginalia_status)
            return httpx.Response(200, content=(FIX / "marginalia.json").read_bytes())
        if host == "www.gd.example.org":
            return httpx.Response(
                200,
                content=(NEWS / "article.html").read_bytes(),
                headers={"content-type": "text/html"},
            )
        raise AssertionError(f"unexpected request to {req.url}")

    def client(self) -> PoliteClient:
        return PoliteClient(
            transport=httpx.MockTransport(self.handler),
            min_interval=0,
            sleep=lambda _s: None,
            max_retries=0,
        )

    def hosts(self) -> set[str]:
        return {r.url.host for r in self.requests}


def _docs(session: Session) -> list[Document]:
    session.expire_all()
    return list(
        session.scalars(
            select(Document)
            .join(Source, Source.id == Document.source_id)
            .where(Source.slug == "test-gdelt")
        )
    )


def _leads(session: Session) -> dict[str, SearchLead]:
    session.expire_all()
    return {lead.domain: lead for lead in session.scalars(select(SearchLead))}


def test_repository_queries_file_validates() -> None:
    topics = search.load_topics(search.get_settings().reference_dir / "search_queries.yaml")
    energy = next(t for t in topics if t.slug == "energy")
    assert energy.ir == 9
    queries = energy.gdelt_queries()
    assert len(queries) > 1  # GDELT refuses long OR lists
    assert queries[0].startswith('("robo de energía" OR')
    assert any('"granja de criptomonedas"' in q for q in queries)  # proposed terms too
    assert all(q.endswith("sourcecountry:mexico") for q in queries)
    assert energy.marginalia
    uxs = next(t for t in topics if t.slug == "uxs")
    assert (uxs.ir, uxs.gdelt_queries()) == (8, [])  # Marginalia only
    assert uxs.marginalia


def test_gdelt_hits_on_registered_sites_are_stored_and_others_become_leads(
    seeded: Session, raw_dir: Path
) -> None:
    web = Web()
    with web.client() as client:
        assert search.run_search("gdelt", client=client) == 0
    # The registered outlet's article was fetched; the other two sites never were.
    assert web.hosts() == {"api.gdeltproject.org", "www.gd.example.org"}
    (doc,) = _docs(seeded)
    assert doc.source_url.endswith("/granja-sintetica-robo-de-energia")
    assert doc.pipeline_status == "new"
    assert doc.original_text  # full text from the page, as the feed would store it
    leads = _leads(seeded)
    assert set(leads) == {"noticias.unregistered.example.net", "pending.example.org"}
    assert all(lead.status == "new" and lead.document_id is None for lead in leads.values())
    assert leads["pending.example.org"].title == "Retiran diablitos sintéticos en una colonia"
    run = seeded.scalars(select(IngestRun).where(IngestRun.job == "search-gdelt-energy")).one()
    assert run.params["hits"] == 3  # the same articles from each query count once
    assert (run.params["on_registered_sites"], run.params["new_leads"]) == (1, 2)
    query = next(r for r in web.requests if r.url.host == "api.gdeltproject.org").url.params
    assert '"conexión clandestina"' in query["query"]

    # A second run is incremental and stores nothing twice.
    web2 = Web()
    with web2.client() as client:
        search.run_search("gdelt", client=client)
    assert len(_docs(seeded)) == 1
    assert len(_leads(seeded)) == 2
    assert "www.gd.example.org" not in web2.hosts()  # already stored, not re-fetched
    second = next(r for r in web2.requests if r.url.host == "api.gdeltproject.org").url.params
    assert second["startdatetime"] > query["startdatetime"]


def test_marginalia_key_goes_in_a_header_never_a_url(seeded: Session, raw_dir: Path) -> None:
    web = Web()
    with web.client() as client:
        assert search.run_search("marginalia", client=client) == 0
    calls = [r for r in web.requests if r.url.host == "api2.marginalia-search.com"]
    assert calls
    assert all(r.headers["API-Key"] == KEY for r in calls)
    assert not any(KEY in str(r.url) for r in web.requests)
    assert calls[0].url.params["query"] == "robo de energía CFE"
    lead = _leads(seeded)["blog.unregistered.example.net"]
    assert (lead.provider, lead.snippet) == (
        "marginalia",
        "Notas sintéticas sobre conexiones clandestinas.",
    )
    assert len(_docs(seeded)) == 1  # the hit on the registered outlet


def test_marginalia_rate_limit_defers_the_run(seeded: Session, raw_dir: Path) -> None:
    web = Web(marginalia_status=503)
    with web.client() as client:
        search.run_search("marginalia", client=client)
    run = seeded.scalars(select(IngestRun).where(IngestRun.job == "search-marginalia-energy")).one()
    assert run.status == "deferred"


def test_a_lead_is_fetched_once_its_site_is_registered(seeded: Session, raw_dir: Path) -> None:
    # Found while the outlet had no feed; it has one now, so the next run fetches it.
    seeded.add(
        SearchLead(
            url_key="https://www.gd.example.org/nota/anterior",
            url="https://www.gd.example.org/nota/anterior",
            domain="gd.example.org",
            provider="gdelt",
            topic="energy",
            query="synthetic",
            title="Nota sintética anterior",
            status="new",
        )
    )
    seeded.commit()
    web = Web()
    with web.client() as client:
        search.run_search("gdelt", client=client)
    lead = _leads(seeded)["gd.example.org"]
    assert lead.status == "fetched"
    assert lead.document_id is not None
    assert seeded.get_one(Document, lead.document_id).source_url == lead.url


def test_a_dismissed_site_stays_dismissed(seeded: Session, raw_dir: Path) -> None:
    with Web().client() as client:
        search.run_search("gdelt", client=client)
    assert search.dismiss(seeded, "pending.example.org") == 1
    seeded.commit()
    summary = search.lead_summary(seeded)
    assert [row["domain"] for row in summary] == ["noticias.unregistered.example.net"]
    seeded.execute(SearchLead.__table__.delete().where(SearchLead.domain == "pending.example.org"))
    seeded.add(
        SearchLead(
            url_key="https://pending.example.org/old",
            url="https://pending.example.org/old",
            domain="pending.example.org",
            provider="gdelt",
            topic="energy",
            query="synthetic",
            status="dismissed",
        )
    )
    seeded.commit()
    with Web().client() as client:  # the same site turns up again
        search.run_search("gdelt", client=client)
    statuses = {
        lead.url: lead.status
        for lead in seeded.scalars(
            select(SearchLead).where(SearchLead.domain == "pending.example.org")
        )
    }
    assert set(statuses.values()) == {"dismissed"}
