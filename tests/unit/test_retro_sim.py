"""P3 two-hand simulation on a synthetic board (plan §4.5)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from tcwsim.retro.contract import parse_result
from tcwsim.retro.event import load_event, pair_boards
from tcwsim.retro.sim import candidates, deals, order, sim_lines, simulate, wilson
from tests.unit.test_retro_import import build


def _pb(tmp_path):
    ev = load_event(build(tmp_path))
    return pair_boards(ev, ("甲一", "甲二"))[0]  # NS, 4S by North, made


def test_deals_keep_our_hands_and_repeat_with_the_seed(tmp_path):
    pb = _pb(tmp_path)
    a, b, c = deals(pb, 5, 7), deals(pb, 5, 7), deals(pb, 5, 8)
    assert a == b and a != c
    hands = pb.line.src.deal.hands
    for d in a:
        n, e, s, w = d[2:].split()
        assert n == ".".join(hands["N"][x] for x in "SHDC")
        assert s == ".".join(hands["S"][x] for x in "SHDC")
        assert len(e.replace(".", "")) == 13 and len(w.replace(".", "")) == 13


def test_candidates_include_actual_neighbours_games_and_slams(tmp_path):
    pb = _pb(tmp_path)  # NS fit: spades 13, diamonds 13
    c = candidates(pb)
    want = {(3, "S"), (4, "S"), (5, "S"), (6, "S"), (5, "D"), (6, "D"), (3, "N"), (6, "N")}
    assert c[0] == (4, "S", 0)  # the actual contract first
    assert set(c) == {(lv, st, 0) for lv, st in want}


def test_simulate_counts_and_lines(tmp_path):
    pb = _pb(tmp_path)
    a = simulate(pb, n=6, seed=1)
    run = {r.contract: r for r in a.runs}
    assert run["4S"].made == 6 and run["4S"].mean_imp == 0  # the actual contract
    assert run["6S"].made == 6 and run["6S"].mean_imp > 2  # North holds every spade
    assert "6S" in [r.contract for r in a.ask]
    assert order(a)[0] in ("6S", "6D")
    text = "\n".join(sim_lines(a, simulate(pb, n=6, seed=2)))
    assert "6/6" in text and "排序不變" in text and "值得追問" in text


def test_wilson_never_says_certain():
    lo, hi = wilson(400, 400)
    assert hi == 1.0 and lo < 1.0
    lo, hi = wilson(329, 400)
    assert 0.77 < lo < 0.79 and 0.85 < hi < 0.87


@pytest.mark.parametrize("text", ["4SXN4", "4SXXN4"])
def test_doubled_actual_contract_is_its_own_baseline(tmp_path, text):
    pb = _pb(tmp_path)
    dbl = SimpleNamespace(line=pb.line, direction=pb.direction, room=pb.room,
                          declared=True, result=parse_result(text))
    a = simulate(dbl, n=6, seed=1)
    run = {r.contract: r for r in a.runs}
    actual = text[:-2]  # 4SX / 4SXX
    assert a.runs[0].contract == actual and a.runs[0].note == "實際合約"
    assert run[actual].mean_imp == 0 and actual not in [r.contract for r in a.ask]
    assert run["4S"].note == "假設不被賭倍"  # the undoubled twin, labelled
    assert run["4S"].mean_imp < 0  # 13 tricks: doubled scores more
    assert "4♠X" in "\n".join(sim_lines(a))
