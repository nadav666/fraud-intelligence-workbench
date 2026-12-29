"""Runtime configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from fraud_workbench.paths import resolve_user_path


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return int(raw)


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return float(raw)


@dataclass(frozen=True)
class WorkbenchConfig:
    """Process-wide defaults for SQL guardrails, paths, and the LLM adapter."""

    db_path: Path
    sql_row_limit: int = 1000
    sql_timeout_seconds: float = 15.0
    llm_provider: str = "mock"
    llm_max_tokens: int = 4096
    llm_max_rounds: int = 8
    llm_max_cost_usd: float = 1.0
    llm_model: str = ""
    auditor_llm_provider: str = "mock"
    auditor_llm_max_tokens: int = 4096
    auditor_llm_max_rounds: int = 4
    auditor_llm_max_cost_usd: float = 1.0
    auditor_llm_model: str = ""

    @classmethod
    def from_env(cls) -> WorkbenchConfig:
        db = os.environ.get("FRAUD_WORKBENCH_DB", "output/demo/warehouse.duckdb")
        return cls(
            db_path=resolve_user_path(db),
            sql_row_limit=_env_int("FRAUD_SQL_ROW_LIMIT", 1000),
            sql_timeout_seconds=_env_float("FRAUD_SQL_TIMEOUT_SECONDS", 15.0),
            llm_provider=os.environ.get("FRAUD_LLM_PROVIDER", "mock").strip().lower()
            or "mock",
            llm_max_tokens=_env_int("FRAUD_LLM_MAX_TOKENS", 4096),
            llm_max_rounds=_env_int("FRAUD_LLM_MAX_ROUNDS", 8),
            llm_max_cost_usd=_env_float("FRAUD_LLM_MAX_COST_USD", 1.0),
            llm_model=os.environ.get("FRAUD_LLM_MODEL", "").strip(),
            auditor_llm_provider=os.environ.get("AUDITOR_LLM_PROVIDER", "mock").strip().lower()
            or "mock",
            auditor_llm_max_tokens=_env_int("AUDITOR_LLM_MAX_TOKENS", 4096),
            auditor_llm_max_rounds=_env_int("AUDITOR_LLM_MAX_ROUNDS", 4),
            auditor_llm_max_cost_usd=_env_float("AUDITOR_LLM_MAX_COST_USD", 1.0),
            auditor_llm_model=os.environ.get("AUDITOR_LLM_MODEL", "").strip(),
        )
