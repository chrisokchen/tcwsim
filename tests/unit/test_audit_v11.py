"""Health check v1.1 (plan R1-11): reviewed overlaps carry a fingerprint of both rules
(AUD-03), an unlabelled system shows 「未標記」 (AUD-04), three ratios (AUD-07)."""

from __future__ import annotations

import re

import pytest

pytest.importorskip("bbdsl")

from tcwsim.audit import core, report
from tests.unit.test_audit import DOC, FIT, NOFIT


def _summary(doc):
    s = core.Summary("t")
    for i in range(1, 4):
        s.add(core.analyse_deal(doc, FIT, seed=i))
    s.add(core.analyse_deal(doc, NOFIT, seed=9))
    return s


def _load(tmp_path, text, name):
    p = tmp_path / f"{name}.bbdsl.yaml"
    p.write_text(text, encoding="utf-8")
    return core.load(p)


def _line(doc, s, winner="2NT", loser="4♠"):
    p = next(p for p in s.pairs.values()
             if report.sym(p.winner.bid) == winner and report.sym(p.loser.bid) == loser)
    k = report.pair_key(p)
    return p, f"{k[0]} ; {k[1]} ; {k[2]} ; 有支持先 2NT ; {report.pair_fp(p)} ; v1"


def test_reviewed_with_fingerprint_relisted_after_rule_change(tmp_path):
    doc = _load(tmp_path, DOC, "a")
    s = _summary(doc)
    p, line = _line(doc, s)
    f = tmp_path / "reviewed.txt"
    f.write_text(line + "\n", encoding="utf-8")
    rev = report.load_reviewed(f)
    assert rev[report.pair_key(p)] == "有支持先 2NT" and rev[report.pair_key(p)].version == "v1"
    text = report.render(s, doc, reviewed=rev)
    assert "已審 1 組不列" in text and "已審但規則已改" not in text
    # change the loser's condition (4S now from 11 points): the same line no longer holds
    changed = DOC.replace("""      - bid: 4S
        priority: 20
        meaning:
          description: {zh-TW: 四張支持，進局}
          hand: {hcp: {min: 12}""", """      - bid: 4S
        priority: 20
        meaning:
          description: {zh-TW: 四張支持，進局}
          hand: {hcp: {min: 11}""")
    assert changed != DOC
    doc2 = _load(tmp_path, changed, "b")
    s2 = _summary(doc2)
    text2 = report.render(s2, doc2, reviewed=rev)
    assert "已審 0 組不列" in text2 and "已審但規則已改" in text2
    # a change elsewhere (a description) keeps the acceptance
    doc3 = _load(tmp_path, DOC.replace("{zh-TW: 其他}", "{zh-TW: 其餘}"), "c")
    assert "已審 1 組不列" in report.render(_summary(doc3), doc3, reviewed=rev)


def test_old_format_line_accepted_with_a_hint(tmp_path):
    doc = _load(tmp_path, DOC, "a")
    s = _summary(doc)
    f = tmp_path / "r.txt"
    f.write_text("1♠ ; 2NT ; 4♠ ; 舊格式\n", encoding="utf-8")
    text = report.render(s, doc, reviewed=report.load_reviewed(f))
    assert "已審 1 組不列" in text and "沒有指紋（舊格式）" in text


def test_unlabelled_system_shows_unmarked(tmp_path):
    plain = re.sub(r"\n\s*notes: \{[^}]*\}", "", DOC)
    assert "status" not in plain
    doc = _load(tmp_path, plain, "plain")
    text = report.render(_summary(doc), doc)
    row = next(x for x in text.splitlines() if x.startswith("| 3. 工作預設"))
    assert "未標記" in row and "%" not in row


def test_three_ratios(tmp_path):
    doc = _load(tmp_path, DOC, "a")
    text = report.render(_summary(doc), doc)
    assert "| 節點被走到 | 規則確實執行 | 叫牌完整、可計分 |" in text
    row = text.split("| 節點被走到 | 規則確實執行 | 叫牌完整、可計分 |")[1].splitlines()[2]
    assert row.count("%") == 3 and "3／4 副沒有缺口" in row     # NOFIT stops in a force
