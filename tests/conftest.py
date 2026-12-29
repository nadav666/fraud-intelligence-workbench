from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))


@pytest.fixture
def repo_root() -> Path:
    return ROOT


@pytest.fixture
def sample_csv(repo_root: Path) -> Path:
    return repo_root / "data" / "samples" / "transactions_sample.csv"


@pytest.fixture
def dataset1_full(repo_root: Path) -> Path | None:
    path = repo_root / "data" / "external" / "transactions.csv.gz"
    if path.exists():
        return path
    return None
