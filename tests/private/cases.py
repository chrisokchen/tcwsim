"""Helpers for the private case pack (see ``tests/conftest.py``, fixture ``cases``)."""

from __future__ import annotations

from pathlib import Path


def variant_path(private: Path, cases: dict, v: str, sfx: str = "") -> Path:
    """A variant definition of the case pack (pattern ``definitions.variant``)."""
    return private / cases["definitions"]["variant"].format(v=v, sfx=sfx)
