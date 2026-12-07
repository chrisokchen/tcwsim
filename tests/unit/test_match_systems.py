"""Match format A (plan R3-3, R3-2, R3-4): play, resume, classify, report."""

from __future__ import annotations

from pathlib import Path

import pytest

from tcwsim.match import analysis as A
from tcwsim.match import report as MR
from tcwsim.match import systems as MS
from tests.unit.test_run_var import fake_dd

FIX = Path(__file__).resolve().parents[1] / "fixtures"
TOY = str(FIX / "toy.bbdsl.yaml")
SEATS_TOY = str(FIX / "toy-seats.bbdsl.yaml")


def solver(pbns):
    return [fake_dd(p) for p in pbns]


def play(tmp: Path, systems: dict, n: int = 40, shard: int = 10, seed: int = 7):
    spec = MS.MatchSpec(systems, n, seed, shard)
    MS.run(spec, tmp / "run", tmp / "dd", solver=solver)
    return MS.load(tmp / "run")


def test_same_system_twice_gives_zero(tmp_path):
    _, boards = play(tmp_path, {"X": TOY, "Y": TOY})
    p = A.pair(boards, "X", "Y")
    assert len(p.scored) == len(boards)
    assert all(r.d == 0 and r.div is None and r.out == "同合約" for r in p.rows)


def test_label_swap_flips_the_sign(tmp_path):
    _, boards = play(tmp_path, {"A": TOY, "B": SEATS_TOY}, n=80)
    ab, ba = A.pair(boards, "A", "B"), A.pair(boards, "B", "A")
    assert [r.d for r in ab.rows] == [None if r.d is None else -r.d for r in ba.rows]
    assert any(r.d for r in ab.rows)          # the two toys do differ somewhere


def test_resume_plays_only_missing_shards(tmp_path):
    meta, boards = play(tmp_path, {"X": TOY, "Y": SEATS_TOY})
    shard = tmp_path / "run" / "boards-0002.jsonl"
    before = shard.read_text(encoding="utf-8")
    shard.unlink()
    with pytest.raises(FileNotFoundError):
        MS.load(tmp_path / "run")             # a partial run is never read as complete
    meta2, boards2 = play(tmp_path, {"X": TOY, "Y": SEATS_TOY})
    assert shard.read_text(encoding="utf-8") == before
    assert boards2 == boards and meta2 == meta


def test_other_settings_are_refused(tmp_path):
    play(tmp_path, {"X": TOY, "Y": TOY})
    with pytest.raises(MS.FingerprintMismatch, match="n"):
        play(tmp_path, {"X": TOY, "Y": TOY}, n=50)
    with pytest.raises(MS.FingerprintMismatch, match="systems"):
        play(tmp_path, {"X": TOY, "Y": SEATS_TOY})


def test_rotation_is_the_audit_rotation():
    from tcwsim.audit.core import rotation
    assert all(MS.rotation(i) == rotation(i) for i in range(32))
    assert MS.rotation(5) == ("E", "NS")


def test_situation_reads_the_cards_not_the_calls():
    # North 17 balanced, first North-South hand to speak when North or West deals
    pbn = "N:AK2.KQ3.QJ42.Q32 QJ3.J54.K53.J654 T54.A762.A76.K87 9876.T98.T98.AT9"
    f = A.features(pbn, "N", "none")
    assert f.situation == "首家 15–17 平均" and f.seat == 1
    # East deals: South speaks first and has 11, so South is the class hand
    g = A.features(pbn, "E", "NS")
    assert g.who == "首家" and g.seat == 2 and g.vul == "us"
    assert g.situation == "首家 11–12 平均"
    assert f.ns_hcp == "26–28" and f.fit == "無八張配合"


def test_partner_or_weak_class():
    weak_first = "N:T54.A762.T76.987 AK2.KQ3.QJ42.Q32 QJ3.J54.K53.J654 9876.T98.A98.KT9"
    f = A.features(weak_first, "N", "none")      # North 5, South 9
    assert f.situation == A.WEAK
    strong_partner = "N:T54.A762.T76.987 QJ3.J54.K53.J654 AK2.KQ3.QJ42.Q32 9876.T98.A98.KT9"
    g = A.features(strong_partner, "N", "none")
    assert g.situation == "同伴 15–17 平均" and g.seat == 3


@pytest.mark.parametrize("a, b, label", [
    ([4, "S", 0, "N"], [4, "S", 0, "N"], "同合約"),
    ([4, "S", 0, "N"], [6, "S", 0, "N"], "滿貫與否"),
    ([3, "N", 0, "S"], [2, "N", 0, "S"], "成局與否"),
    (None, [2, "C", 0, "S"], "叫與不叫"),
    ([4, "H", 0, "N"], [3, "N", 0, "S"], "換門或 NT"),
    ([2, "S", 0, "N"], [3, "S", 0, "N"], "同門不同階"),
    ([3, "N", 0, "N"], [3, "N", 0, "S"], "換莊家"),
])
def test_outcome_labels(a, b, label):
    assert A.outcome(a, b) == label


def test_divergence_counts_the_sides_calls():
    a = {"calls": "P P 1S P 2S P P P"}
    b = {"calls": "P P 1S P 4S P P P"}
    # dealer E: E P, S P, W P... South's calls are at 1 and 5; North's at 3
    assert A.divergence(a, b, "E") == (3, "P P 1S P", "2S", "4S")
    assert A.divergence(a, a, "E") is None


def test_report_and_show(tmp_path):
    meta, boards = play(tmp_path, {"A": TOY, "B": SEATS_TOY}, n=80)
    text = MR.build(meta, boards, tmp_path / "run")
    for head in ("## 結論", "## 主表", "## 漏斗與品質", "## 工作預設的影響", "## 覆蓋",
                 "## 強弱表", "## 其他分法", "## 第一個分歧", "## 牌例"):
        assert head in text
    s = MR.show(meta, boards[3])
    assert s.startswith("牌號 3：") and "A：" in s and "B：" in s


def test_conclusion_says_direction_open_when_missing_could_flip_it():
    assert MR.conclusion(1.0, 0.5, 1.5, "A", "B").startswith("B 比 A 好")
    assert MR.conclusion(-1.0, -1.5, -0.5, "A", "B").startswith("A 比 B 好")
    assert "分不出高下" in MR.conclusion(0.1, -0.5, 0.7, "A", "B")
    s = MR.conclusion(1.0, 0.5, 1.5, "A", "B", bounds=(-3.0, 4.0))
    assert s.startswith("全體方向待定") and "B 比 A 好" in s
    assert MR.conclusion(1.0, 0.5, 1.5, "A", "B", bounds=(0.2, 4.0)).startswith("B 比 A 好")


def test_stop_rule_when_the_edge_comes_from_working_defaults(tmp_path):
    # B gains only on boards where its table used a working default (【預】) and loses
    # a little elsewhere: overall B looks better, without the defaults A is better
    meta, boards = play(tmp_path, {"A": TOY, "B": TOY}, n=80)
    boards = [bd for bd in boards if bd["t"]["A"]["score"] is not None]
    for bd in boards:
        tb = bd["t"]["B"]
        if bd["i"] % 2 == 0:
            tb["score"] += 600
            tb["status"] = ["預"] * len(tb["status"])
        else:
            tb["score"] -= 50
            tb["status"] = [""] * len(tb["status"])
        bd["t"]["A"]["status"] = [""] * len(bd["t"]["A"]["status"])
    text = MR.build(meta, boards, tmp_path / "run")
    concl = text.split("## 抬頭")[0]
    assert "B 比 A 好" in concl and "**停損**" in concl and "A 比 B 好" in concl
    assert "停損觸發" in concl and "### A 對 B（停損）" in text
    assert "（停損：不判讀" in text


def test_no_stop_when_the_direction_holds(tmp_path):
    meta, boards = play(tmp_path, {"A": TOY, "B": TOY}, n=80)
    boards = [bd for bd in boards if bd["t"]["A"]["score"] is not None]
    for bd in boards:
        bd["t"]["B"]["score"] += 50
        for k in "AB":
            bd["t"][k]["status"] = [""] * len(bd["t"][k]["status"])
    concl = MR.build(meta, boards, tmp_path / "run").split("## 抬頭")[0]
    assert "方向相同" in concl and "停損" not in concl
