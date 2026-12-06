"""Spec-driven variant study (plan R1-12) on the toy definition, stages and lock."""

from __future__ import annotations

import json

import pytest

pytest.importorskip("bbdsl")
pytest.importorskip("endplay")

from tcwsim.cli import main
from tcwsim.experiment import study
from tests.unit.test_run_var import EDITS
from tests.unit.test_situation_engine import TOY

SPEC = """\
name: toy-cont
kind: variant
question: 1♠–2NT 之後改叫 3NT 好不好？
positive: candidate
definitions:
  base: defs/base.bbdsl.yaml
  candidates: {cont: defs/cont.bbdsl.yaml}
opportunity:
  dealer: N
  opening: [1H, 1S]
  east: style
  south: {support_min: 4}
styles: [保守, 積極]
layers: [quiet, contest]
scoring: {type: imp, view: NS, vul: [none, NS, EW, both], combine: mean}
standards:
  primary: contest
  min_effect_per24: 0.05
  ci_halfwidth_per24: 0.5
  pilot_boards: 6000
  holdout_boards: 3000
  decision_rule: v1
seeds: {pilot: 2, main: 3, holdout: 4}
shortcut: first_response
engine: {mode: strict, opponents: after_1M-v0.1}
"""


@pytest.fixture()
def priv(tmp_path, monkeypatch):
    monkeypatch.setenv("TCWSIM_PRIVATE", str(tmp_path))
    (tmp_path / "defs").mkdir()
    text = TOY.read_text(encoding="utf-8")
    (tmp_path / "defs" / "base.bbdsl.yaml").write_text(text, encoding="utf-8")
    (tmp_path / "defs" / "cont.bbdsl.yaml").write_text(EDITS["cont"](text), encoding="utf-8")
    spec = tmp_path / "exp.yaml"
    spec.write_text(SPEC, encoding="utf-8")
    return tmp_path, spec


def test_stages_and_lock(priv):
    root, spec = priv
    out = study.run_stage(spec, "pilot", progress=lambda *_: None)
    for f in ("report.md", "report-full.md", "review.md", "notes.md", "examples.pbn",
              "pack.zip", "timing.txt", "cells.json"):
        assert (out / f).exists(), f
    assert (root / "runs" / "toy-cont" / "registration.json").exists()
    assert "## 1. 結論" in (out / "report-full.md").read_text(encoding="utf-8")
    cells = json.loads((out / "cells.json").read_text(encoding="utf-8"))
    assert cells["n_natural"] == 6000 and cells["shortcut"] == "first_response"
    # main without a size, then with a size; then a forbidden change is refused
    with pytest.raises(Exception, match="main_boards"):
        study.run_stage(spec, "main", progress=lambda *_: None)
    with pytest.raises(study.StudyError, match="封存"):
        study.run_stage(spec, "holdout", progress=lambda *_: None)
    spec.write_text(SPEC.replace("decision_rule: v1", "decision_rule: v1\n  main_boards: 4000"),
                    encoding="utf-8")
    study.run_stage(spec, "main", progress=lambda *_: None)
    assert (root / "runs" / "toy-cont" / "sealed.json").exists()
    spec.write_text(SPEC.replace("decision_rule: v1", "decision_rule: v1\n  main_boards: 4000")
                    .replace("min_effect_per24: 0.05", "min_effect_per24: 0.01"), encoding="utf-8")
    with pytest.raises(study.StudyError, match="min_effect_per24"):
        study.run_stage(spec, "holdout", progress=lambda *_: None)


def test_unsupported_refused_by_name(priv):
    _, spec = priv
    spec.write_text(SPEC.replace("south: {support_min: 4}", "south: {support_min: 4, hcp: [6, 9]}")
                    .replace("opponents: after_1M-v0.1", "opponents: after_1M-v9"),
                    encoding="utf-8")
    with pytest.raises(study.StudyError) as e:
        study.run_stage(spec, "pilot", progress=lambda *_: None)
    assert "opportunity.south" in str(e.value) and "after_1M-v9" in str(e.value)
    assert main(["run-var", str(spec)]) == 1


def test_isolated_replay_from_pack(priv, tmp_path_factory):
    """R1-14: a new folder, only the pack, a fresh double-dummy cache: same tables,
    same pairs, same main table. A tampered input is refused."""
    _, spec = priv
    out = study.run_stage(spec, "pilot", progress=lambda *_: None)
    fresh = tmp_path_factory.mktemp("replay") / "r"
    assert study.replay(out / "pack.zip", fresh, "pilot", progress=lambda *_: None) == []
    assert (fresh / "dd").exists() and (fresh / "replay" / "pool").exists()
    with pytest.raises(study.StudyError, match="空資料夾"):
        study.replay(out / "pack.zip", fresh, "pilot", progress=lambda *_: None)
    # a cell traces back to its two tables
    from tcwsim.experiment import run_var as RV
    res, _ = RV.load(fresh / "results")
    keys = {t.key for t in res.tables}
    p = next(p for p in res.pairs if p.layer == "contest" and any(c.d for c in p.cells))
    c = next(c for c in p.cells if c.d)
    assert c.base_key in keys and (c.cand_key in keys or p.tags.get("proven"))
    # tampering with an input in the pack is caught by its hash
    import zipfile
    bad = tmp_path_factory.mktemp("bad") / "pack.zip"
    with zipfile.ZipFile(out / "pack.zip") as zin, zipfile.ZipFile(bad, "w") as zout:
        for i in zin.infolist():
            data = zin.read(i.filename)
            if i.filename == "inputs/cont.bbdsl.yaml":
                data += b"\n# changed\n"
            zout.writestr(i, data)
    with pytest.raises(ValueError, match="cont"):
        study.replay(bad, tmp_path_factory.mktemp("bad2") / "r", "pilot",
                     progress=lambda *_: None)


def test_report_options_and_holdout_against_main(priv):
    """breakdown by vul, pending decisions in section 11, rule v2, and the holdout
    report taking the main conclusion style by style."""
    _, spec = priv
    text = (SPEC.replace("decision_rule: v1", "decision_rule: v2\n  main_boards: 4000")
            + "breakdown: [M, vul]\npending: [收緊版門檻請確認]\n"
            + "hypothesis: 續叫改 3NT 比較好\n")
    spec.write_text(text, encoding="utf-8")
    quiet = {"progress": lambda *_: None}
    pilot = study.run_stage(spec, "pilot", **quiet)
    rep = (pilot / "report-full.md").read_text(encoding="utf-8")
    assert "依 vul" in rep and "| both |" in rep and "全部牌都是這個身價" in rep
    assert "- 收緊版門檻請確認" in rep and "判讀規則 v2" in rep
    assert "假設（事前寫下）：續叫改 3NT 比較好" in rep
    assert "| 次序 | 北 | 東 | 南 | 西 |" in (pilot / "report.md").read_text(encoding="utf-8")
    # pending may change after the pilot (it is report text, not a standard)
    spec.write_text(text.replace("[收緊版門檻請確認]", "[已確認]"), encoding="utf-8")
    study.run_stage(spec, "main", **quiet)
    spec.write_text(text.replace("[收緊版門檻請確認]", "[已確認, 封存後補記]"), encoding="utf-8")
    hold = study.run_stage(spec, "holdout", **quiet)       # report text only: allowed
    rep = (hold / "report-full.md").read_text(encoding="utf-8")
    assert "結論以主跑為準，逐風格對照這個保留批次" in rep
    assert "| 風格 | 主跑 | 保留批次 | 方向一致 |" in rep and "- 封存後補記" in rep


@pytest.mark.parametrize(("add", "word"), [
    ("breakdown: [M, seat]\n", "breakdown"),
    ("sensitivity: {wide: defs/cont.bbdsl.yaml}\n", "sensitivity"),
    ("review: {boards: 30}\n", "review"),
])
def test_unread_fields_refused(priv, add, word):
    _, spec = priv
    spec.write_text(SPEC + add, encoding="utf-8")
    with pytest.raises(study.StudyError, match=word):
        study.run_stage(spec, "pilot", progress=lambda *_: None)


def test_scoring_vul_subset_refused(priv):
    _, spec = priv
    spec.write_text(SPEC.replace("vul: [none, NS, EW, both]", "vul: [none]"), encoding="utf-8")
    with pytest.raises(study.StudyError, match="scoring.vul"):
        study.run_stage(spec, "pilot", progress=lambda *_: None)
