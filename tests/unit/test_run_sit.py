"""Situation pipeline (plan R1-9) on the toy definition: witness boards, South-only
point count, pairwise report."""

from __future__ import annotations

import random

import pytest

pytest.importorskip("bbdsl")

from tcwsim.engine.hand import Hand
from tcwsim.engine.system import DefinitionBidder
from tcwsim.experiment import run_sit as RS
from tests.unit.test_run_var import fake_dd
from tests.unit.test_situation_engine import TOY, hand, random_deal


@pytest.fixture()
def toy():
    return DefinitionBidder.load(TOY)


def test_west_bids_4s_over_4h(toy):
    h = random_deal(random.Random(1), keep={"N": hand("A2 AKJ32 AQ5 432"),
                                             "W": hand("KQJT987 4 K2 765")})
    run = RS.bid_situation(h, toy, "H", "4H", "contest", "none", "保守", "legacy")
    assert run.calls[3] == "4S", run.calls
    assert run.trace[3].layer == "opponent"


def test_suit_over_4s_starts_at_five(toy):
    h = random_deal(random.Random(2), keep={"N": hand("AKJ32 2 AQ5 432"),
                                             "W": hand("4 AQJT987 K2 765")})
    run = RS.bid_situation(h, toy, "S", "4S", "contest", "none", "保守", "legacy")
    assert run.calls[3] == "5H", run.calls


def test_pass_lets_west_balance(toy):
    # South passes 1S; West balances; North-South follow the pass continuation
    h = random_deal(random.Random(3), keep={"N": hand("AKJ32 Q2 AQ5 432"),
                                             "W": hand("4 KQ9873 K82 A65")})
    run = RS.bid_situation(h, toy, "S", "P", "contest", "none", "保守", "legacy")
    assert run.calls[:3] == ["1S", "P", "P"] and run.calls[3] != "P", run.calls
    assert run.trace[3].rule_id.endswith("/balance"), run.trace[3].rule_id
    assert all(t.rule_id == "pass_continuation" for t in run.trace[4:] if t.seat in "NS")


def test_south_points_reach_south_only(toy):
    """While a board runs, the override holds South's hand only; North (and everyone
    else) is valued with real points. The toy's tree never asks South again after the
    forced call, so the override's effect on South is shown directly below."""
    south = hand("KJ954 Q2 K83 J74")             # Q in the doubleton: 10 HCP, 8 useful
    assert RS.useful_points(south) == 8 and south.hcp == 10
    snapshots, north_points = [], set()
    real = toy.tree

    def spy(me: Hand, path):
        snapshots.append(dict(toy.hcp_override))
        if me.pbn() != south.pbn():
            north_points.add(toy.hcp_override.get(me.pbn(), me.hcp))
        return real(me, path)

    toy.tree = spy
    h = random_deal(random.Random(4), keep={"N": hand("AQT82 AK5 Q92 A6"), "S": south})
    boards = [RS.SitBoard("w1", "N:" + " ".join(h[s].pbn() for s in "NESW"), "8-9",
                          ["保守"], fake_dd("w1"))]
    RS.run(boards, toy, "S", ["2S", "3S"], layers=["contest"], styles=["保守"],
           south_points="useful_5332")
    assert snapshots and all(s == {south.pbn(): 8} for s in snapshots)
    assert north_points == {h["N"].hcp}
    assert toy.hcp_override == {}                            # removed after the board
    # the override does change South's own choice: 10 HCP invites (3S); with 8 useful
    # points and five spades the pre-empt (up to 9) comes first
    toy.tree = real
    assert toy.intent(south, ["1S"]) == "3S"
    toy.hcp_override[south.pbn()] = 8
    assert toy.intent(south, ["1S"]) == "4S"


def test_pairwise_report(toy):
    rng = random.Random(5)
    boards = []
    while len(boards) < 40:
        h = random_deal(rng)
        if toy.intent(h["N"], []) != "1S" or h["S"].n("S") < 3:
            continue
        pbn = "N:" + " ".join(h[s].pbn() for s in "NESW")
        boards.append(RS.SitBoard(str(len(boards)), pbn, "x", ["保守", "積極"], fake_dd(pbn)))
    res = RS.run(boards, toy, "S", ["P", "2S", "4S"], layers=["quiet", "contest"],
                 styles=["保守"], mode="legacy")
    assert len(res.pairs) == 40 * 2 * 3
    text = RS.report(res, ["quiet", "contest"], ["保守"], None, "toy 1S")
    assert "| 全部 | Pass | 2S | 40 |" in text and "未估" in text and "最佳" in text
    ps = res.cell_pairs("2S", "4S", "contest", "保守")
    back = res.cell_pairs("4S", "2S", "contest", "保守")
    assert len(ps) == 40 and not back
    with_freq = RS.pair_table(res, "contest", "保守", ["x"], {"x": 0.01})
    assert "未估" not in with_freq
