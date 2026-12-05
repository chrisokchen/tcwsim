"""audit-diff and definition variants (plan R1-4 points 3-4), on synthetic material."""

from __future__ import annotations

import json
import sys
import textwrap

import pytest

pytest.importorskip("bbdsl")

from tcwsim.audit import core, diff
from tcwsim.experiment import variants as V
from tests.unit.test_audit import DOC, FIT, NOFIT

# The fix: 4S tried before 2NT, and 2C gets a continuation (3NT).
FIXED = (DOC.replace("      - bid: 4S\n        priority: 20", "      - bid: 4S\n        priority: 5")
         .replace("""          forcing: game
          notes: {status: 原, source: §4}""", """          forcing: game
          notes: {status: 原, source: §4}
        continuations:
          - bid: 3NT
            priority: 10
            meaning:
              description: {zh-TW: 成局}
              notes: {status: 補, source: §4}"""))

GOLD = ("A ; N ; AKJ32 Q9 A95 Q83 ; Q954 AK3 KJ2 J42 ; T7 J8742 Q87 AK5 ; 86 T65 T643 T976"
        " ; 1S 4S ; 0 ; 想要直接 4♠\n")


@pytest.fixture(scope="module")
def paths(tmp_path_factory):
    d = tmp_path_factory.mktemp("diff")
    (d / "old.bbdsl.yaml").write_text(DOC, encoding="utf-8")
    (d / "new.bbdsl.yaml").write_text(FIXED, encoding="utf-8")
    (d / "gold.txt").write_text(GOLD, encoding="utf-8")
    return d


def _summary(doc):
    s = core.Summary("t")
    for i in range(1, 4):
        s.add(core.analyse_deal(doc, FIT, seed=i))
    s.add(core.analyse_deal(doc, NOFIT, seed=9))
    return s


def test_problems_gone_and_new(paths):
    old = core.load(paths / "old.bbdsl.yaml")
    new = core.load(paths / "new.bbdsl.yaml")
    assert FIXED != DOC and "priority: 5" in FIXED and "bid: 3NT" in FIXED
    po, pn = diff.problems(_summary(old), None), diff.problems(_summary(new), None)
    assert ("shadowed", ("1S", "4S")) in po and ("shadowed", ("1S", "4S")) not in pn
    assert ("forcing_stop", "1S 2C") in po and ("forcing_stop", "1S 2C") not in pn
    # the fix has a cost the report must show: 2NT is now the one never reached
    assert ("shadowed", ("1S", "2NT")) in pn and ("shadowed", ("1S", "2NT")) not in po


def test_compare_end_to_end(paths):
    d = diff.compare(paths / "old.bbdsl.yaml", paths / "new.bbdsl.yaml", 300, 1,
                     gold_path=paths / "gold.txt")
    assert [(a.tag, b.tag) for a, b in d.gold_changed] == [("XX", "OK")]
    assert diff._gold_score(d.old.golds) == "0/1" and diff._gold_score(d.new.golds) == "1/1"
    for seed in d.changed:
        assert d.old.boards[seed].auction != d.new.boards[seed].auction
    assert set(d.clean_changed) <= set(d.changed)
    assert all(not d.old.boards[s].flags for s in d.clean_changed)
    unchanged = set(d.old.boards) - set(d.changed)
    assert all(d.old.boards[s].auction == d.new.boards[s].auction for s in unchanged)
    text = diff.render(d)
    for h in ("## 1. 消失的問題", "## 2. 新的問題", "## 3. 標準答案結果改變", "| A | XX | OK |"):
        assert h in text


def test_same_definition_has_no_difference(paths):
    d = diff.compare(paths / "old.bbdsl.yaml", paths / "old.bbdsl.yaml", 100, 1)
    assert not (d.gone or d.added or d.changed or d.gold_changed)


# ------------------------------------------------------------------- variants
GEN = textwrap.dedent("""
    import os, pathlib
    out = pathlib.Path(os.environ.get("TCW_OUT", "LIVE.bbdsl.yaml"))
    acc = os.environ.get("TCW_ACCEPT", "") or "base"
    if acc not in ("base", "wide", "tight", "noop"):
        raise ValueError(acc)
    leak = os.environ.get("TCW_LEAK", "")
    body = "accept: " + ("base" if acc == "noop" else acc) + "\\n" + leak
    out.write_text(body, encoding="utf-8", newline="\\n")
""")


@pytest.fixture()
def gen(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "build.py").write_text(GEN, encoding="utf-8")
    base = tmp_path / "ref.yaml"
    base.write_text("accept: base\n", encoding="utf-8", newline="\n")
    return src, V.sha256(base)


def test_variants_build(gen, tmp_path, monkeypatch):
    src, h = gen
    monkeypatch.setenv("TCW_LEAK", "leaked")          # must not reach the generator
    monkeypatch.setenv("TCW_ACCEPT", "wide")          # nor this one
    out = tmp_path / "defs"
    built = V.build(src, out, dict([V.parse_variant("tight:TCW_ACCEPT=tight")]),
                    base_hash=h[:12], python=sys.executable)
    assert [b.name for b in built] == ["base", "tight"]
    assert (out / "base.bbdsl.yaml").read_text(encoding="utf-8") == "accept: base\n"
    assert (out / "tight.bbdsl.yaml").read_text(encoding="utf-8") == "accept: tight\n"
    assert not (src / "LIVE.bbdsl.yaml").exists()      # never wrote to the default path
    m = json.loads((out / "variants.json").read_text(encoding="utf-8"))
    assert m["variants"][1]["env"] == {"TCW_ACCEPT": "tight"} and "build.py" in m["source_files"]


def test_variants_refuse(gen, tmp_path):
    src, h = gen
    with pytest.raises(V.VariantError, match="不等於登錄值"):
        V.build(src, tmp_path / "a", {}, base_hash="0" * 12, python=sys.executable)
    with pytest.raises(V.VariantError, match="逐位元相同"):
        V.build(src, tmp_path / "b", {"x": {"TCW_ACCEPT": "noop"}}, base_hash=h,
                python=sys.executable)
    with pytest.raises(V.VariantError, match="失敗"):
        V.build(src, tmp_path / "c", {"x": {"TCW_ACCEPT": "bogus"}}, base_hash=h,
                python=sys.executable)
    for bad in ("base:TCW_ACCEPT=wide", "x:", "x:TCW_ACCEPT", ":A=1"):
        with pytest.raises(V.VariantError):
            V.parse_variant(bad)
    assert V.parse_variant("b:TCW_1M4M=B, TCW_ACCEPT=wide") == (
        "b", {"TCW_1M4M": "B", "TCW_ACCEPT": "wide"})
