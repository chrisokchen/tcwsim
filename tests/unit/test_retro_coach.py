"""P2 coach modules on synthetic boards: two comparisons, same contract, leads,
families (plan §4.2-4.4, §4.6)."""

from __future__ import annotations

from tcwsim.dd.solver import dd_tables
from tcwsim.retro.coach import (
    alternative,
    families,
    lead_sensitive,
    lead_table,
    level_alternatives,
    same_contract,
)
from tcwsim.retro.coach_book import write_coach_book
from tcwsim.retro.contract import parse_result
from tcwsim.retro.event import load_event, pair_boards
from tests.unit.test_retro_import import build

# round 1 board 1 (no one vulnerable): open room 4SN4 (team 1 NS), closed 3SN4
# (team 1 EW defends); round 2 board 1: team 1's NS pair sits in the closed room


def _boards(tmp_path, names=("甲三", "甲四")):
    ev = load_event(build(tmp_path))
    return ev, pair_boards(ev, names)


def test_alternative_fixes_the_other_room(tmp_path):
    _, pbs = _boards(tmp_path)  # 甲三 甲四: EW in the closed room of round 1
    pb = pbs[0]
    assert pb.result.text.startswith("3SN4") and pb.declared is False
    a = alternative(pb, "4SN4")  # as if the other table's contract was played here
    assert a.own_score == -420 and a.direct_imp == -6
    assert a.team_value == 0 and a.team_change == -6  # 420 - 420 = 0 for the team


def test_alternative_for_ns_pair(tmp_path):
    _, pbs = _boards(tmp_path, ("甲一", "甲二"))  # NS in the open room
    pb = pbs[0]
    a = alternative(pb, "3SN4")
    assert a.own_score == 170 and a.direct_imp == -6 and a.team_value == 0


def test_level_alternatives_keep_tricks(tmp_path):
    _, pbs = _boards(tmp_path, ("甲一", "甲二"))
    assert level_alternatives(pbs[0]) == ["3SN4", "5SN-1", "6SN-2"]
    assert all(parse_result(t).tricks == 10 for t in level_alternatives(pbs[0]))


def test_same_contract_leaves_own_table_out_and_widens(tmp_path):
    _, pbs = _boards(tmp_path, ("甲一", "甲二"))
    pb = pbs[0]  # 4SN4, Mean 300 (NS)
    r = parse_result
    pb.line.freq_ns = [(r("4SN4"), 420, 3), (r("4SN-1"), -50, 1), (r("4SS4"), 420, 2)]
    sc = same_contract(pb)
    assert (sc.scope, sc.tables) == ("同莊位", 3)  # 4 tables by North, ours left out
    assert sc.spread == {"4SN4": 2, "4SN-1": 1}
    # IMPs vs Mean 300 from NS: 420 -> +3 (twice), -50 -> -8; mean -2/3
    assert abs(sc.baseline - (3 + 3 - 8) / 3) < 1e-9
    assert abs(sc.diff - (pb.field_imp - sc.baseline)) < 1e-9
    pb.line.freq_ns = [(r("4SN4"), 420, 1), (r("4SS4"), 420, 2)]
    assert same_contract(pb).scope == "同莊方"
    pb.line.freq_ns = [(r("4SN4"), 420, 1)]
    assert same_contract(pb).scope == "無場上基準"


def test_lead_table(tmp_path):
    _, pbs = _boards(tmp_path)
    pb = pbs[0]  # 3S by North; East leads, holding all the hearts
    leads = lead_table(pb)
    assert len(leads) == 13 and all(c.startswith("♥") for c, _ in leads)
    assert all(t == 13 for _, t in leads)  # North holds all the spades
    assert not lead_sensitive(pb)


def test_families_from_hands(tmp_path):
    _, pbs = _boards(tmp_path, ("甲一", "甲二"))
    pb = pbs[0]
    [dd] = dd_tables([pb.line.src.deal.pbn_deal()])
    f = families(pb, dd)
    # NS: all spades and all diamonds, 20 HCP; 13 tricks in spades
    assert f.labels[0] == "大滿貫區"
    assert "小滿貫區" in f.labels
    assert "我方 20 點" in f.cards


def test_coach_book(tmp_path):
    ev, pbs = _boards(tmp_path, ("甲一", "甲二"))
    from tcwsim.retro.pack import CAT_GOOD, Candidate

    p = write_coach_book(ev, ("甲一", "甲二"), pbs, [Candidate(CAT_GOOD, pbs[0], "x")], [],
                         tmp_path)
    text = p.read_text(encoding="utf-8")
    assert "【原表】" in text and "【計算】" in text and "決策品質**：未定" in text
    assert "## 附錄：全部牌" in text


def test_alternative_in_board_points(tmp_path):
    from tcwsim.retro.scoring import Scoring

    _, pbs = _boards(tmp_path, ("甲一", "甲二"))
    pb = pbs[0]  # 4SN4 (420) against 3SN4 (170): a won board
    bam = Scoring("BAM", 5, 2)
    a = alternative(pb, "3SN4", bam)  # same as the other room: a tie
    assert (a.team_value, a.team_change) == (2, -3) and a.direct_imp == -6
    assert alternative(pb, "3SN4", Scoring("未知")).team_change is None


def test_coach_book_survives_a_missing_card(tmp_path):
    from tcwsim.retro.pack import CAT_LOSS, Candidate

    ev = load_event(build(tmp_path, tamper="short"))
    pbs = pair_boards(ev, ("甲一", "甲三"))  # round 2: we defend 1NE-1 on board 1
    pb = pbs[0]
    assert pb.declared is False and pb.line.src.deal.card_count == 50
    book = write_coach_book(ev, ("甲一", "甲三"), pbs, [Candidate(CAT_LOSS, pb, "測試")], [],
                            tmp_path / "out")
    text = book.read_text(encoding="utf-8")
    assert "題卡｜可挽回的失分：第 2 圈第 1 牌" in text  # the section is still there
    assert "缺牌圖" in text and "1NE-1" in text
