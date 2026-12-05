"""tools/check_private.py (plan R1-13)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("check_private", ROOT / "tools" / "check_private.py")
cp = importlib.util.module_from_spec(_spec)
sys.modules["check_private"] = cp
_spec.loader.exec_module(cp)  # type: ignore[union-attr]

ALLOWED = {"tests/fixtures/toy.bbdsl.yaml"}


def run(files: dict[str, str]):
    return cp.check(list(files), files.get, ALLOWED)


def test_public_toy_definition_passes():
    r = run({"tests/fixtures/toy.bbdsl.yaml": "bbdsl: '0.3'\n"})
    assert not r.blocked


def test_private_definition_blocked():
    r = run({"ccwLog/1201def-TCW-v1.3_Opus55.bbdsl.yaml": "x"})
    assert r.blocked and r.blocked[0][1] == "private folder"


def test_same_name_moved_elsewhere_still_blocked():
    r = run({"tcwsim/systems/1201def-TCW-v1.3_Opus55.bbdsl.yaml": "x"})
    assert r.blocked and "definition" in r.blocked[0][1]
    r = run({"tests/fixtures/TCW.bbdsl.yaml": "x"})
    assert r.blocked and "ALLOWED" in r.blocked[0][1]


def test_private_folders_blocked():
    for p in ("runs/x.json", "data/a.pbn", "refs/book.md", "ccwLog/exp/a.yaml"):
        assert run({p: ""}).blocked


def test_normal_change_passes_and_hints_do_not_block():
    r = run({"tcwsim/report/records.py": "status = '預'  # explain 【預】 markers\n",
             "README.md": "plain text"})
    assert not r.blocked
    assert any("status marker" in h for _, h in r.hints)


def test_allowed_file_parsing(tmp_path):
    f = tmp_path / "ALLOWED"
    f.write_text("# reviewed synthetic files\ntests/fixtures/toy.bbdsl.yaml  # toy\n\n", "utf-8")
    assert cp.allowed_fixtures(f) == {"tests/fixtures/toy.bbdsl.yaml"}
