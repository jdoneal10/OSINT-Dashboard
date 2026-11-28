"""Priority-topic panels (ADR 0009): escalation rungs, summaries and the topic filter.
All events are synthetic."""

from __future__ import annotations

import datetime as dt
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.analytics.priority import uxs_rung
from app.db.models import Event, Source

NOW = dt.datetime(2026, 11, 20, tzinfo=dt.UTC)


@pytest.mark.parametrize(
    ("platform", "payloads", "rung"),
    [
        ("suas_multirotor", ["camera_or_thermal"], 1),
        ("unknown", [], 1),
        ("fpv", ["none_reported"], 3),
        ("suas_multirotor", ["release_mechanism"], 4),
        ("suas_multirotor", ["explosive_or_grenade"], 4),
        ("fpv", ["ied"], 5),
        ("fpv", ["explosive_or_grenade", "release_mechanism"], 5),
    ],
)
def test_uxs_rung(platform: str, payloads: list[str], rung: int) -> None:
    assert uxs_rung(platform, payloads) == rung


@pytest.fixture
def topics(seeded: Session) -> dict[str, int]:
    src = Source(slug="synthetic-press", name="Synthetic Press", source_type="rss",
                 reliability="B")  # fmt: skip
    seeded.add(src)
    seeded.flush()

    def ev(key: str, day: dt.date, **kw: Any) -> int:
        e = Event(source_id=src.id, source_key=key, retrieved_at=NOW, event_date=day,
                  event_type=kw.pop("event_type", "Strategic developments"),
                  admin1_name=kw.pop("state", "Michoacán"), in_aoi=kw.pop("in_aoi", True),
                  prompt_version="extract-v9", **kw)  # fmt: skip
        seeded.add(e)
        seeded.flush()
        return e.id

    ids = {
        "attack": ev("a", dt.date(2026, 10, 3), event_type="Explosions/Remote violence",
                     uxs_activity="employment", uxs_platform="fpv",
                     uxs_missions=["attack"], uxs_payloads=["explosive_or_grenade"]),
        "watch": ev("b", dt.date(2026, 11, 2), uxs_activity="employment",
                    uxs_platform="suas_multirotor", uxs_missions=["surveillance"],
                    uxs_payloads=["camera_or_thermal"], state="Sinaloa"),
        "seized": ev("c", dt.date(2026, 11, 9), uxs_activity="recovery_or_seizure",
                     uxs_platform="suas_multirotor", uxs_payloads=["release_mechanism"]),
        "abroad": ev("d", dt.date(2026, 11, 9), uxs_activity="employment",
                     uxs_platform="fpv", in_aoi=False),
        "mining": ev("e", dt.date(2026, 11, 5), grid_interaction="theft",
                     energy_method="illegal_line_connection",
                     energy_powered=["crypto_mining"], energy_facilitator="none_reported",
                     energy_scale="130 mining rigs", state="Sinaloa"),
        "plain": ev("f", dt.date(2026, 11, 6), event_type="Battles"),
        # ADR 0014: a non-theft grid interaction that also carries an indicator, and an
        # indicator alone.
        "cutoff": ev("g", dt.date(2026, 10, 20), event_type="Riots",
                     grid_interaction="deliberate_outage_or_sabotage",
                     energy_indicators=["outage_in_contested_area"]),
        "tap": ev("h", dt.date(2026, 11, 7), energy_indicators=["fuel_theft"], state="Puebla"),
        "tap_abroad": ev("i", dt.date(2026, 11, 7), energy_indicators=["fuel_theft"],
                         in_aoi=False),
    }  # fmt: skip
    seeded.commit()
    return ids


def test_uxs_summary_and_ladder(client: TestClient, topics: dict[str, int]) -> None:
    body = client.get("/priority/uxs").json()
    assert (body["total"], body["sources"]) == (3, 1)  # out-of-AOI event left out
    assert body["acled_events"] == 0  # all news-derived here
    assert body["breakdown"]["activity"] == {"employment": 2, "recovery_or_seizure": 1}
    assert body["breakdown"]["platform"] == {"suas_multirotor": 2, "fpv": 1}
    assert [m["month"] for m in body["months"]] == ["2026-10", "2026-11"]
    assert body["states"] == {"Michoacán": 2, "Sinaloa": 1}
    ladder = {r["rung"]: r for r in body["ladder"]}
    assert (ladder[1]["use"], ladder[4]["capability"], ladder[5]["use"]) == (1, 1, 1)
    assert ladder[5]["first_seen"] == "2026-10-03"
    assert all(r["captured"] for r in body["ladder"])  # ADR 0009 amendment 2
    assert [ladder[r]["use"] + ladder[r]["capability"] for r in (6, 7, 8)] == [0, 0, 0]
    assert "owner framework" in body["ladder_note"]
    assert "not of underlying activity" in body["caveat"]
    windowed = client.get("/priority/uxs", params={"start": "2026-11-01"}).json()
    assert windowed["total"] == 2
    everywhere = client.get("/priority/uxs", params={"include_out_of_aoi": True}).json()
    assert everywhere["total"] == 4


def test_energy_summary(client: TestClient, topics: dict[str, int]) -> None:
    body = client.get("/priority/energy-theft").json()
    assert body["total"] == 1
    assert body["breakdown"]["powered"] == {"crypto_mining": 1}
    assert body["breakdown"]["method"] == {"illegal_line_connection": 1}
    assert body["states"] == {"Sinaloa": 1}


def test_electricity_layers_are_counted_apart(client: TestClient, topics: dict[str, int]) -> None:
    body = client.get("/priority/electricity").json()
    reported, indicators = body["reported"], body["indicators"]
    # Layer 1: every reported grid interaction, theft as one kind.
    assert reported["total"] == 2
    assert reported["breakdown"]["kind"] == {"theft": 1, "deliberate_outage_or_sabotage": 1}
    # Theft detail comes only from the theft case.
    assert reported["breakdown"]["method"] == {"illegal_line_connection": 1}
    assert reported["breakdown"]["powered"] == {"crypto_mining": 1}
    assert [m["month"] for m in reported["months"]] == ["2026-10", "2026-11"]
    # Layer 2: an indicator never turns into a reported case, and an event can be in both.
    assert indicators["total"] == 2  # out-of-AOI tap left out
    assert indicators["breakdown"]["indicator"] == {"outage_in_contested_area": 1, "fuel_theft": 1}
    assert indicators["states"] == {"Michoacán": 1, "Puebla": 1}
    assert "not a theft claim" in body["indicator_note"]
    assert "not of underlying activity" in reported["caveat"]
    everywhere = client.get("/priority/electricity", params={"include_out_of_aoi": True}).json()
    assert everywhere["indicators"]["total"] == 3
    windowed = client.get("/priority/electricity", params={"start": "2026-11-01"}).json()
    assert (windowed["reported"]["total"], windowed["indicators"]["total"]) == (1, 1)


def test_events_filter_by_electricity_layer(client: TestClient, topics: dict[str, int]) -> None:
    grid = client.get("/events", params={"topic": "grid"}).json()["items"]
    assert {e["id"] for e in grid} == {topics["mining"], topics["cutoff"]}
    ind = client.get("/events", params={"topic": "energy_indicator"}).json()["items"]
    assert {e["id"] for e in ind} == {topics["cutoff"], topics["tap"]}
    cutoff = next(e for e in ind if e["id"] == topics["cutoff"])
    assert (cutoff["grid_interaction"], cutoff["energy_indicators"]) == (
        "deliberate_outage_or_sabotage",
        ["outage_in_contested_area"],
    )


def test_events_topic_filter_and_fields(client: TestClient, topics: dict[str, int]) -> None:
    uxs = client.get("/events", params={"topic": "uxs"}).json()["items"]
    assert {e["id"] for e in uxs} == {topics["attack"], topics["watch"], topics["seized"]}
    both = client.get("/events", params={"topic": ["uxs", "energy_theft"]}).json()["items"]
    assert len(both) == 4
    mining = next(e for e in both if e["id"] == topics["mining"])
    assert (mining["energy_powered"], mining["energy_scale"]) == (
        ["crypto_mining"],
        "130 mining rigs",
    )
    attack = client.get(f"/events/{topics['attack']}").json()
    assert (attack["uxs_platform"], attack["uxs_payloads"]) == ("fpv", ["explosive_or_grenade"])


@pytest.mark.parametrize(
    ("platform", "payloads", "capabilities", "rung"),
    [
        ("unknown", ["explosive_or_grenade"], ["coordinated_multi_uxs"], 6),
        ("fpv", ["ied"], ["relay_or_repeater"], 7),
        ("unknown", [], ["coordinated_multi_uxs", "autonomy"], 8),
        ("fpv", ["ied"], [], 5),
    ],
)
def test_a_reported_capability_sets_rungs_6_to_8(
    platform: str, payloads: list[str], capabilities: list[str], rung: int
) -> None:
    # ADR 0009 amendment 2: each event counts once, at its highest rung.
    assert uxs_rung(platform, payloads, capabilities) == rung
