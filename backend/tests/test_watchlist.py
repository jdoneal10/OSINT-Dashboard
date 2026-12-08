"""Watchlist reference data (Phase 4, PLAN.md decision 23): cited chemicals and goods with HS
codes, loaded idempotently; entries removed from the YAML are pruned and unlinked."""

from __future__ import annotations

import datetime as dt
import shutil
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import WATCHLIST_IR, WATCHLIST_ROLES, Seizure, Source, WatchlistItem
from app.reference.load import ReferenceDataError, load_reference, parse_reference_dir


def test_every_role_maps_to_an_ir() -> None:
    assert set(WATCHLIST_IR) == set(WATCHLIST_ROLES)


def test_repository_watchlist_is_cited_and_coded() -> None:
    parsed, _ = parse_reference_dir(get_settings().reference_dir)
    assert parsed.watchlist is not None
    items = parsed.watchlist.items
    assert {i.role for i in items} >= {"precursor", "essential", "drone_component",
                                       "mining_hardware", "firearm", "ammunition"}  # fmt: skip
    for item in items:
        assert item.sources, item.slug
        if item.hs_specific:
            assert item.hs, f"{item.slug}: hs_specific without an HS code"
    by_slug = {i.slug: i for i in items}
    # Spot checks against the cited lists (EU Annex I, 21 CFR 1310.02, USITC HTS).
    assert (by_slug["npp"].hs, by_slug["npp"].cas) == ("2933.37", "39742-60-4")
    assert (by_slug["anpp"].hs, by_slug["anpp"].hs_specific) == ("2933.36", True)
    assert by_slug["4-ap"].hs == "2933.39"
    assert not by_slug["4-ap"].hs_specific  # a basket subheading
    assert by_slug["crypto-mining-machines"].hs == "8543.70"
    assert by_slug["revolvers-pistols"].hs == "9302"


def test_prunes_removed_entries_and_unlinks_seizures(
    session: Session, ref_fixture_dir: Path, tmp_path: Path
) -> None:
    load_reference(session, ref_fixture_dir)
    session.commit()
    chem = session.scalars(select(WatchlistItem).where(WatchlistItem.slug == "test-chemical")).one()
    src = Source(slug="test-src", name="Test", source_type="rss", reliability="B")
    session.add(src)
    session.flush()
    seizure = Seizure(
        source_id=src.id,
        source_key="s1",
        retrieved_at=dt.datetime.now(dt.UTC),
        seizure_date=dt.date(2026, 12, 1),
        substance="P2P",
        chemical_id=chem.id,
    )
    session.add(seizure)
    session.commit()

    ref = tmp_path / "ref"
    shutil.copytree(ref_fixture_dir, ref)
    path = ref / "watchlist.yaml"
    text = path.read_text()
    cut = slice(text.index("  - slug: test-chemical"), text.index("  - slug: test-good"))
    path.write_text(text[: cut.start] + text[cut.stop :])
    load_reference(session, ref)
    session.commit()
    assert session.scalars(select(WatchlistItem.slug)).all() == ["test-good"]
    session.refresh(seizure)
    assert seizure.chemical_id is None


def test_unknown_role_is_rejected(ref_fixture_dir: Path, tmp_path: Path) -> None:
    ref = tmp_path / "ref"
    shutil.copytree(ref_fixture_dir, ref)
    path = ref / "watchlist.yaml"
    path.write_text(path.read_text().replace("role: drone_component", "role: cyber_tool"))
    with pytest.raises(ReferenceDataError, match="unknown role"):
        parse_reference_dir(ref)
