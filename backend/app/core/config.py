"""Application settings, loaded from environment variables (prefix ``OSINT_``) and ``.env``.

Secrets do not live here; see :mod:`app.core.secrets`.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="OSINT_",
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    env: Literal["dev", "test", "ci"] = "dev"
    database_url: str = "postgresql+psycopg://osint:osint@127.0.0.1:5432/osint"
    test_database_url: str = "postgresql+psycopg://osint:osint@127.0.0.1:5432/osint_test"
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )
    log_level: str = "INFO"

    # Phase 2+: enforced against the llm_usage table.
    llm_monthly_budget_usd: float = 75.0
    llm_budget_alert_fraction: float = 0.8

    # Local relevance filter (Ollama on loopback only; ADR 0004).
    ollama_url: str = "http://127.0.0.1:11434"
    # Chosen on the owner's labels (docs/evaluations/2026-11-11-extraction-extract-v3.md):
    # at 0.2 gemma3:4b passed all 14 relevant documents (qwen3:4b missed about 3 in 10).
    # It passes most documents, so Haiku's relevance check does the real filtering; that
    # costs < $0.001 per document, and recall matters more than the extra calls.
    relevance_model: str = "gemma3:4b"
    # Low on purpose (recall over precision): a borderline article costs < $0.001 at Haiku.
    relevance_threshold: float = 0.2

    # ACLED's written consent (2026-11-11, ADR 0006) allows sending ACLED data to Claude for
    # this project. Set OSINT_ACLED_LLM_CONSENT=false if that consent is withdrawn: the
    # gateway then refuses any ACLED-derived input again (EULA s.7.1).
    acled_llm_consent: bool = True

    # Extraction backlogs at or above this size go through the Message Batches API (50%).
    llm_batch_threshold: int = 25
    llm_batch_max_requests: int = 2000

    # ADR 0013 amendment 3: the pipeline's persons step deletes any stored U.S. person and
    # merges person records that are one person with moderate or high confidence. The owner
    # turned it on on 2026-12-10; OSINT_PERSON_AUTO_PASS=false turns it off.
    person_auto_pass: bool = True
    # ADR 0013 amendment 3, the owner's choice: a person reported in the United States with no
    # nationality reported is presumed a U.S. person and not stored (EO 12333's presumption).
    # False: such a record is stored hidden (us_person) until a source reports a nationality.
    us_person_presumed_from_location: bool = True

    worker_heartbeat_minutes: int = 5
    scheduled_ingest: bool = True
    # ACLED coverage: 1 = six Mexican border states (Phase 1), 2 = all of Mexico (Phase 2).
    acled_aoi_phase: int = 2

    repo_root: Path = REPO_ROOT
    # Raw source snapshots (gitignored). Overridable so tests never write into the repo.
    data_raw_dir: Path = REPO_ROOT / "data" / "raw"
    # Annotated map snapshot specs and their PNG exports (gitignored; analytic products).
    data_snapshots_dir: Path = REPO_ROOT / "data" / "snapshots"

    @property
    def reference_dir(self) -> Path:
        return self.repo_root / "data" / "reference"

    @property
    def raw_dir(self) -> Path:
        return self.data_raw_dir


@lru_cache
def get_settings() -> Settings:
    return Settings()
