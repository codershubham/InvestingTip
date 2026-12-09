"""Runtime settings loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv

_ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
load_dotenv(_ENV_FILE)

LlmTask = Literal["macro", "analyst", "default"]

# OpenRouter free-tier models (Sep 2026 live :free endpoints), ordered by preference.
# Shared fallback chain — used when task-specific lists are empty / exhausted.
# Not random: each pipeline task starts at the head of its list, then walks
# this shared chain on 429 / 5xx / timeout / empty / malformed JSON.
DEFAULT_FREE_MODELS: tuple[str, ...] = (
    "nvidia/nemotron-3-ultra-550b-a55b:free",
    "poolside/laguna-s-2.1:free",
    "nvidia/nemotron-3.5-lightning:free",
    "nvidia/nemotron-3-super-120b-a12b:free",
    "inclusionai/ling-3.0-flash-fin:free",
    "google/gemma-4-26b-a4b-it:free",
    "google/gemma-4-31b-it:free",
    "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free",
    "poolside/laguna-xs-2.1:free",
    "z-ai/glm-5.2:free",
    "openrouter/free",
)

# Macro sector pick: prefer models that return JSON (not chain-of-thought scratchpads).
DEFAULT_MACRO_MODELS: tuple[str, ...] = (
    "google/gemma-4-26b-a4b-it:free",
    "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free",
    "poolside/laguna-xs-2.1:free",
    "nvidia/nemotron-3.5-lightning:free",
    "inclusionai/ling-3.0-flash-fin:free",
)

# Value analyst: strongest free reasoners first, then finance-tuned / fast JSON.
DEFAULT_ANALYST_MODELS: tuple[str, ...] = (
    "nvidia/nemotron-3-ultra-550b-a55b:free",
    "nvidia/nemotron-3-super-120b-a12b:free",
    "poolside/laguna-s-2.1:free",
    "inclusionai/ling-3.0-flash-fin:free",
    "google/gemma-4-31b-it:free",
    "z-ai/glm-5.2:free",
    "nvidia/nemotron-3.5-lightning:free",
)


@dataclass(frozen=True)
class Settings:
    """Immutable application settings."""

    openrouter_api_key: str
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_models: tuple[str, ...] = DEFAULT_FREE_MODELS
    openrouter_models_macro: tuple[str, ...] = DEFAULT_MACRO_MODELS
    openrouter_models_analyst: tuple[str, ...] = DEFAULT_ANALYST_MODELS

    # Email — supports Gmail SMTP or Resend SMTP relay
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    email_from: str = ""
    email_to: str = ""

    # Optional Resend HTTP API (preferred over SMTP when set)
    resend_api_key: str = ""

    # Screening thresholds (value investing hard filters)
    max_debt_to_equity: float = 0.5
    min_roe: float = 15.0  # percent
    min_margin_of_safety_pct: float = 20.0  # only alert if MoS >= this

    # Soft-guide entry timing (never changes ALERT → WATCHLIST)
    entry_gap_pct: float = 2.0  # open vs prior close gap-down threshold
    entry_falling_5d_pct: float = -8.0  # 5d return ≤ this → falling_knife
    entry_falling_20d_pct: float = -15.0  # 20d return ≤ this → falling_knife
    entry_caution_5d_pct: float = -4.0  # 5d return ≤ this → caution

    # Pipeline limits
    max_sectors: int = 2
    max_candidates_per_sector: int = 8
    max_analyst_candidates: int = 5
    llm_max_retries: int = 3
    llm_timeout_seconds: int = 90
    http_user_agent: str = (
        "ValueInvestingAlert/1.0 (+https://github.com; research-only)"
    )

    dry_run: bool = False
    log_level: str = "INFO"

    def models_for_task(self, task: LlmTask = "default") -> tuple[str, ...]:
        """Return ordered model list for a pipeline stage (with shared fallback)."""
        if task == "macro":
            primary = self.openrouter_models_macro
        elif task == "analyst":
            primary = self.openrouter_models_analyst
        else:
            primary = self.openrouter_models

        seen: set[str] = set()
        ordered: list[str] = []
        for model in (*primary, *self.openrouter_models):
            if model not in seen:
                seen.add(model)
                ordered.append(model)
        return tuple(ordered) or DEFAULT_FREE_MODELS

    def validate(self) -> list[str]:
        """Return a list of missing/invalid configuration problems."""
        problems: list[str] = []
        if not self.openrouter_api_key:
            problems.append("OPENROUTER_API_KEY is required")
        if not self.email_to:
            problems.append("EMAIL_TO is required")
        if not self.resend_api_key:
            if not self.smtp_user or not self.smtp_password:
                problems.append(
                    "Either RESEND_API_KEY or SMTP_USER + SMTP_PASSWORD is required"
                )
            if not self.email_from:
                problems.append("EMAIL_FROM is required when using SMTP")
        elif not self.email_from:
            problems.append("EMAIL_FROM is required (Resend verified sender)")
        return problems


def _clean_secret(raw: str | None) -> str:
    """Strip whitespace and wrapping quotes from env values."""
    if not raw:
        return ""
    return raw.strip().strip('"').strip("'")


def _parse_models(raw: str | None, fallback: tuple[str, ...]) -> tuple[str, ...]:
    if not raw or not raw.strip():
        return fallback
    models = tuple(m.strip() for m in raw.split(",") if m.strip())
    return models or fallback


def _env(name: str, default: str) -> str:
    """Return the env var, falling back to default when unset or blank (CI passes unset secrets as '')."""
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    return value.strip()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Load settings once per process."""
    shared = _parse_models(os.getenv("OPENROUTER_MODELS"), DEFAULT_FREE_MODELS)
    return Settings(
        openrouter_api_key=_clean_secret(os.getenv("OPENROUTER_API_KEY")),
        openrouter_base_url=_env(
            "OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"
        ).rstrip("/"),
        openrouter_models=shared,
        openrouter_models_macro=_parse_models(
            os.getenv("OPENROUTER_MODELS_MACRO"), DEFAULT_MACRO_MODELS
        ),
        openrouter_models_analyst=_parse_models(
            os.getenv("OPENROUTER_MODELS_ANALYST"), DEFAULT_ANALYST_MODELS
        ),
        smtp_host=_env("SMTP_HOST", "smtp.gmail.com"),
        smtp_port=int(_env("SMTP_PORT", "587")),
        smtp_user=_clean_secret(os.getenv("SMTP_USER")),
        smtp_password=_clean_secret(os.getenv("SMTP_PASSWORD")),
        email_from=_clean_secret(os.getenv("EMAIL_FROM")),
        email_to=_clean_secret(os.getenv("EMAIL_TO")),
        resend_api_key=_clean_secret(os.getenv("RESEND_API_KEY")),
        max_debt_to_equity=float(_env("MAX_DEBT_TO_EQUITY", "0.5")),
        min_roe=float(_env("MIN_ROE", "15.0")),
        min_margin_of_safety_pct=float(_env("MIN_MARGIN_OF_SAFETY_PCT", "20.0")),
        entry_gap_pct=float(_env("ENTRY_GAP_PCT", "2.0")),
        entry_falling_5d_pct=float(_env("ENTRY_FALLING_5D_PCT", "-8.0")),
        entry_falling_20d_pct=float(_env("ENTRY_FALLING_20D_PCT", "-15.0")),
        entry_caution_5d_pct=float(_env("ENTRY_CAUTION_5D_PCT", "-4.0")),
        max_sectors=int(_env("MAX_SECTORS", "2")),
        max_candidates_per_sector=int(_env("MAX_CANDIDATES_PER_SECTOR", "8")),
        max_analyst_candidates=int(_env("MAX_ANALYST_CANDIDATES", "5")),
        llm_max_retries=int(_env("LLM_MAX_RETRIES", "3")),
        llm_timeout_seconds=int(_env("LLM_TIMEOUT_SECONDS", "90")),
        dry_run=_env("DRY_RUN", "false").lower() in {"1", "true", "yes"},
        log_level=_env("LOG_LEVEL", "INFO").upper(),
    )
