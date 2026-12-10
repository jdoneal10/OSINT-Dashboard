from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import FirearmTrace
from app.ingest import atf

FIXTURE = Path(__file__).parent / "fixtures" / "atf" / "mexico-2020-2025.html"


def _counts(session: Session) -> dict[tuple[str, str, int], int]:
    session.expire_all()
    return {
        (r.table_name, r.category, r.year): r.traces for r in session.scalars(select(FirearmTrace))
    }


def test_parse_reads_both_tables_and_skips_trace_outcomes() -> None:
    edition = atf.parse(FIXTURE.read_bytes())
    assert edition.as_of == dt.date(2026, 3, 27)
    assert edition.years == [2020, 2021, 2022, 2023, 2024, 2025]
    assert edition.url is not None
    assert edition.url.endswith("firearms-trace-data-mexico-2020-2025")
    assert edition.counts[("source", "total", 2020)] == 21_117
    assert edition.counts[("source", "us_manufactured", 2025)] == 16_406
    assert edition.counts[("source", "us_imported", 2025)] == 6_411
    assert edition.counts[("type", "rifle", 2025)] == 12_669
    assert edition.counts[("type", "total", 2025)] == 32_144
    # Rule 4: nothing from the trace-outcome table (retail purchaser, unable to determine).
    assert {table for table, _, _ in edition.counts} == {"source", "type"}
    assert {cat for _, cat, _ in edition.counts} == {
        *atf.SOURCE_ROWS.values(),
        *atf.TYPE_ROWS.values(),
        "total",
    }


def test_mismatched_rows_are_rejected() -> None:
    broken = FIXTURE.read_bytes().replace(b"<td>12,669</td>", b"<td>12,670</td>", 1)
    with pytest.raises(atf.AtfFormatError, match="sum to"):
        atf.parse(broken)


def test_changed_layout_is_rejected() -> None:
    broken = FIXTURE.read_bytes().replace(b"Types of Firearms Recovered", b"Firearm Kinds", 1)
    with pytest.raises(atf.AtfFormatError, match="no type table"):
        atf.parse(broken)


def test_not_a_mexico_report() -> None:
    other = FIXTURE.read_bytes().replace(b"Mexico - 2020-2025", b"Canada - 2020-2025")
    with pytest.raises(atf.AtfFormatError, match="not an ATF"):
        atf.parse(other)


def test_run_file_is_idempotent_and_keeps_editions(seeded: Session, tmp_path: Path) -> None:
    atf.run_file(FIXTURE)
    first = _counts(seeded)
    assert len(first) == 66
    atf.run_file(FIXTURE)  # same file: skipped
    assert _counts(seeded) == first

    # A later edition revises 2025 and must not overwrite the earlier one.
    later = tmp_path / "later.html"
    later.write_bytes(
        FIXTURE.read_bytes().replace(b"as of March 27, 2026", b"as of March 30, 2027")
    )
    atf.run_file(later)
    seeded.expire_all()
    editions = set(seeded.scalars(select(FirearmTrace.as_of)))
    assert editions == {dt.date(2026, 3, 27), dt.date(2027, 3, 30)}
    row = seeded.scalars(
        select(FirearmTrace).where(FirearmTrace.category == "total", FirearmTrace.year == 2020)
    ).first()
    assert row is not None
    assert row.recovery_country == "MX"
    assert row.source_url is not None
    assert row.source_url.startswith("https://www.atf.gov/")


def test_traces_endpoint_serves_newest_edition_with_revisions(
    seeded: Session, client: TestClient, tmp_path: Path
) -> None:
    assert client.get("/firearms/traces").status_code == 404
    atf.run_file(FIXTURE)
    later = tmp_path / "later.html"
    later.write_bytes(
        FIXTURE.read_bytes()
        .replace(b"as of March 27, 2026", b"as of March 30, 2027")
        .replace(b"<strong>32,144</strong>", b"<strong>32,150</strong>")
        .replace(b"<td>16,406</td>", b"<td>16,410</td>")
        .replace(b"<td>2,151</td>", b"<td>2,153</td>")
        .replace(b"<td>1,509</td>", b"<td>1,513</td>")
        .replace(b"<td>22,817</td>", b"<td>22,821</td>")
        .replace(b"<td>4,997</td>", b"<td>4,999</td>")
        .replace(b"<td>9,327</td>", b"<td>9,329</td>")
    )
    atf.run_file(later)
    body = client.get("/firearms/traces").json()
    assert body["as_of"] == "2027-03-30"
    assert body["editions"] == ["2027-03-30", "2026-03-27"]
    assert body["years"] == [2020, 2021, 2022, 2023, 2024, 2025]
    assert body["totals"][-1] == 32_150
    assert body["previous"] == {
        "as_of": "2026-03-27",
        "totals": dict(
            zip(map(str, body["years"]), [21117, 22846, 27444, 26658, 26759, 32144], strict=True)
        ),
    }
    assert round(body["us_sourced_share"][0], 3) == 0.674
    assert [c["category"] for c in body["source"]] == list(atf.SOURCE_ROWS.values())
    assert body["types"][2] == {
        "category": "rifle",
        "label": "Rifles",
        "values": [6418, 6655, 8489, 8813, 9941, 12669],
    }
    assert "not a random sample" in body["caveats"][0]
    assert body["attribution"].startswith("Source: ATF, Firearms Trace Data: Mexico")
