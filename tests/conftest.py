"""Shared test fixtures.

Private regression data (definitions, old pools and results) lives under the private
root, ``$TCWSIM_PRIVATE`` or ``ccwLog/`` by default, which is not in version control.
Tests marked ``private`` are skipped when the data is missing; the release check lists
how many were collected, run and skipped (plan §9).
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def private_root() -> Path:
    return Path(os.environ.get("TCWSIM_PRIVATE", ROOT / "ccwLog"))


@pytest.fixture(scope="session")
def private() -> Path:
    root = private_root()
    if not (root / "fixtures" / "INVENTORY.md").exists():
        pytest.skip(f"private data not found under {root}")
    return root
