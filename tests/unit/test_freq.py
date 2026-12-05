"""Opportunity predicates and counts (plan R1-6) on synthetic material.

- boundary hands for each predicate; reference and vectorised versions agree on a
  random batch (seed 7, 20,000 deals; re-run when a condition changes)
- the coarse filter never drops an opportunity: the O list equals a brute-force
  recount without the filter
- witness boards: East acts in both styles / only the aggressive style / neither;
  sampling (freq) and auction (engine trace) give the same answer
"""

from __future__ import annotations

import random

import numpy as np
import pytest

pytest.importorskip("bbdsl")

from tcwsim.deal import predicates as P
from tcwsim.deal.dealer import make_batch
from tcwsim.engine import situation as S
from tcwsim.engine.system import DefinitionBidder
from tcwsim.experiment import freq as F
from tests.unit.test_situation_engine import TOY, hand, random_deal


# ------------------------------------------------------------- boundary hands
@pytest.mark.parametrize(("txt", "ok"), [
    ("AKJ32 Q9 A95 Q83", True),       # 16, five spades
    ("AKJ32 Q9 A95 832", True),       # 14
    ("AKJ3 Q92 A95 Q83", False),      # four spades only
    ("KJ432 Q92 Q95 K3", True),       # 11: lowest end
    ("KJ432 Q92 Q95 Q3", False),      # 10
    ("AKQJ2 AK9 KQ4 32", False),      # 22: above the top end
    ("AKQJ2 AK9 KJ4 32", True),       # 21
])
def test_may_open_1m_boundaries(txt, ok):
    assert P.may_open_1m(hand(txt)) is ok


def test_hcp_and_length_edges():
    h = hand("KJ432 Q92 Q95 K3")             # 11 HCP, 5-3-3-2
    assert P.hcp_in(h, 11, 21) and not P.hcp_in(h, 12, 21) and not P.hcp_in(h, 5, 10)
    assert P.length_in(h, "S", 5, 5) and not P.length_in(h, "S", 6)
    assert P.support_min(h, "H", 3) and not P.support_min(h, "H", 4)


def test_reference_equals_vectorised():
    b = make_batch(np.random.default_rng(7), 20_000)
    v_open, v_opp = P.v_may_open_1m(b), P.v_may_be_1m_opportunity(b, 4)
    v_hcp = P.v_hcp_in(b, "S", 6, 9)
    for i in range(len(b)):
        n, s = P.hand_at(b, i, "N"), P.hand_at(b, i, "S")
        assert n.pbn() == b.pbn(i)[2:].split()[0]
        assert v_open[i] == P.may_open_1m(n)
        assert v_opp[i] == P.may_be_1m_opportunity(n, s, 4)
        assert v_hcp[i] == P.hcp_in(s, 6, 9)
    assert 0 < v_opp.sum() < v_open.sum()


# ------------------------------------------------------------ counts
@pytest.fixture(scope="module")
def toy():
    return DefinitionBidder.load(TOY, cache=False)


@pytest.fixture(scope="module")
def short_preempt(tmp_path_factory):
    """Candidate: the 4S/4H pre-empt only up to 7 points (base: 9)."""
    t = TOY.read_text(encoding="utf-8").replace("hand: {hcp: {max: 9}", "hand: {hcp: {max: 7}")
    p = tmp_path_factory.mktemp("freq") / "c.bbdsl.yaml"
    p.write_text(t, encoding="utf-8")
    return DefinitionBidder.load(p, cache=False)


def test_counts_match_brute_force(toy, short_preempt):
    n, seed, batch = 30_000, 11, 10_000
    r = F.count(toy, {"C": short_preempt}, n, seed, batch=batch)
    rng = np.random.default_rng(seed)
    opp, div, by_style = [], [], {s: [] for s in r.styles}
    for k in range(n // batch):
        b = make_batch(rng, batch)
        for i in range(batch):
            north, south = P.hand_at(b, i, "N"), P.hand_at(b, i, "S")
            op = toy.intent(north, [])
            if op not in ("1H", "1S") or south.n(op[1]) < 4:
                continue
            board = k * batch + i
            opp.append(board)
            for s, ok in F.east_passes_all(P.hand_at(b, i, "E"), op[1], r.styles).items():
                if ok:
                    by_style[s].append(board)
            if short_preempt.intent(south, [op]) != toy.intent(south, [op]):
                div.append(board)
    assert r.boards["O"][F.ALL] == opp and r.O == len(opp) > 300
    assert r.boards["C"][F.ALL] == div and r.D("C") == len(div) > 0
    for s in r.styles:
        assert r.boards["O"][s] == by_style[s]
        assert r.boards["C"][s] == [x for x in div if x in set(by_style[s])]
        assert sum(r.opp_style[s].values()) == len(by_style[s])
    # the conservative style passes more often, so it keeps more opportunities
    assert len(by_style["保守"]) > len(by_style["積極"])


# ------------------------------------------------------------ witness boards
NORTH = "AKJ32 Q9 A95 Q83"                    # opens 1S
WITNESS = {
    "both act": ("T7 AKJ84 KQ7 954", {"保守": False, "積極": False}),   # 13, five hearts
    "aggressive only": ("T7 AKJ84 Q76 J54", {"保守": True, "積極": False}),  # 11
    "neither": ("T7 87654 Q76 J54", {"保守": True, "積極": True}),      # 3
}


@pytest.mark.parametrize("name", list(WITNESS))
def test_witness_sampling_equals_auction(toy, name):
    east_txt, passes = WITNESS[name]
    rng = random.Random(3)
    h = random_deal(rng, keep={"N": hand(NORTH), "E": hand(east_txt)})
    assert F.east_passes_all(h["E"], "S") == passes
    for style, ok in passes.items():
        run = S.bid_board(h, toy, 2, "none", style)
        rule = run.trace[1].rule_id
        assert run.calls[:2] == ["1S", "P"]
        assert rule.endswith("east_first_pass" if ok else "east_should_act"), rule
