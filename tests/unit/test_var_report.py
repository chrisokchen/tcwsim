"""Full variant report, review sheet, notes and research PBN/LIN (plan R1-10)."""

from __future__ import annotations

import pytest

pytest.importorskip("bbdsl")

from tcwsim.io import research as IO
from tcwsim.report import var_report as VR
from tests.unit.test_run_var import EDITS, LAYERS, setup  # noqa: F401 - fixture

HEADER = VR.Header(title="玩具：四類候選", question="續叫改變有沒有影響？",
                   definitions={"base": "0" * 64, "cont": "1" * 64}, opponents="after_1M-v0.1",
                   seeds={"freq": 21}, command="python -m pytest tests/unit/test_var_report.py")
ST = VR.Standards(primary="contest", delta=0.05, target_half=0.5)


@pytest.fixture(scope="module")
def full(setup):  # noqa: F811
    return setup[3]


def test_eleven_sections_and_reproducible(full):
    text, pbn = VR.render(full, list(EDITS), LAYERS, HEADER, ST, validation=["A/A 全為 0"],
                          limits=["玩具制度"], decisions=["無"])
    for i, name in enumerate(["結論", "抬頭", "主表", "漏斗與品質", "預設影響", "細分",
                              "非 IMP 數字", "牌例", "驗證", "限制", "要你決定的事"], 1):
        assert f"## {i}. {name}" in text, name
    again, pbn2 = VR.render(full, list(EDITS), LAYERS, HEADER, ST, validation=["A/A 全為 0"],
                            limits=["玩具制度"], decisions=["無"])
    assert text == again and pbn == pbn2                    # RPT-01: same file, same report
    assert "**same**：" in text and "判讀規則 v1" in text
    assert "| 次序 | 北 | 東 | 南 | 西 |" in text and "=" in text
    assert "內部試算" in text and "notes.md" in text
    # the toy has unscorable boards (strict mode): the conclusion must show their bounds
    assert "未完整評分" in text and "全體平均的界限" in text


def test_pbn_reads_back_to_the_result(full):
    _, pbn = VR.render(full, ["cont"], LAYERS, HEADER, ST)
    games = IO.read_pbn(pbn)
    assert games and len(games) % 2 == 0
    tab = {(t.arm, t.board_id, t.vul, t.layer, t.style): t for t in full.tables}
    for g in games:
        arm = "base" if g["Room"] == "Open" else "cont"
        t = tab[(arm, g["Board"], g["vul"], "contest", "保守")]
        assert g["Dealer"] == "N" and g["Deal"] == full.deals[g["Board"]]
        assert g["calls"] == t.calls and g["contract"] == t.contract
        assert g["Declarer"] == t.declarer and g["Result"] == str(t.tricks)


def test_lin_has_real_dealer_vul_and_auction():
    line = IO.lin_research(board="1234567", deal="N:AKJ32.Q9.A95.Q83 T7.J8742.Q87.AK5 "
                           "Q954.AK3.KJ2.J42 86.T65.T643.T976", dealer="N", vul="EW",
                           calls=["1S", "P", "2N", "X", "XX", "P", "P", "P"])
    assert "|md|3S" in line and "|sv|e|" in line
    assert "mb|1S|mb|p|mb|2n|mb|d|mb|r|" in line and "Board 1234567" in line


def test_review_sheet_and_notes_kept(full, tmp_path):
    md, ids = VR.review_sheet(full, "cont", "contest", "保守", n=30, seed=7)
    md2, ids2 = VR.review_sheet(full, "cont", "contest", "保守", n=30, seed=7)
    assert ids == ids2 and md == md2 and 0 < len(ids) <= 30
    assert "抽樣規則" in md and "種子 7" in md
    text, pbn = VR.render(full, ["cont"], LAYERS, HEADER, ST)
    VR.write(tmp_path, text, pbn, md, ids, "toy-batch", "after_1M-v0.1")
    notes = tmp_path / "notes.md"
    assert "toy-batch" in notes.read_text(encoding="utf-8")
    notes.write_text("我的判讀", encoding="utf-8")
    VR.write(tmp_path, text, pbn, md, ids, "toy-batch-2", "after_1M-v0.1")
    assert notes.read_text(encoding="utf-8") == "我的判讀"     # RPT-06: never overwritten
    assert (tmp_path / "report-full.md").exists() and (tmp_path / "examples.pbn").exists()


def test_small_verdict_says_point_estimate():
    """C1: 「略好」 keeps its wording and says it rests on a point estimate."""
    from tcwsim.stats import decide as D
    from tcwsim.stats.freq_ci import Interval as I
    small = D.decide({"保守": I(-0.03, -0.045, -0.015, 0), "積極": I(-0.02, -0.035, -0.005, 0)},
                     0.05, 0.025)
    assert small.sentence == D.BASE_SMALL == "基準略好，差距很小"
    note = VR.small_note(small, 0.05)
    assert len(note) == 1 and "點估計" in note[0] and "0.05" in note[0]
    big = D.decide({"保守": I(0.2, 0.1, 0.3, 0)}, 0.05, 0.5)
    assert VR.small_note(big, 0.05) == []
