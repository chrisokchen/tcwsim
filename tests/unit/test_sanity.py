"""M7 sanity checker: unit checks and seeded-bug detection.

A checker is only useful if it fires when something is wrong. Each test injects a
known defect into the engine (via monkeypatch) and requires the matching flag to
appear far more often than in the unpatched baseline.
"""

from collections import Counter

import pytest

import tcwsim.bidding.engine as eng
from tcwsim.bidding.engine import Board, bid_board
from tcwsim.deal.dealer import Dealer, balanced, hcp_between, length_between
from tcwsim.hand.evaluate import deal_hands
from tcwsim.sanity.checker import check

DEALS = Dealer(seed=404).deal(400, lambda b: hcp_between(b, "E", 15, 17) & balanced(b, "E"))


def flag_counts(code: str) -> Counter:
    c: Counter = Counter()
    for k, pbn in enumerate(DEALS):
        st = bid_board(Board(deal_hands(pbn), code, ns_vul=k % 2 == 1))
        for f in check(st):
            c[f.code] += 1
    return c


@pytest.fixture(scope="module")
def baseline():
    return {code: flag_counts(code) for code in ("LDY", "TCW-A")}


def test_baseline_clean(baseline):
    for c in baseline.values():
        assert c["illegal"] == 0 and c["shown_info"] == 0 and c["too_high"] == 0


def test_detects_advancer_passing_artificial_bid(monkeypatch):
    """Bug: advancer passes partner's artificial two-suiter (Landy 2♣ left in).
    Deals are conditioned on South holding both majors so that Landy 2♣ is frequent."""
    deals = Dealer(seed=405).deal(300, lambda b: hcp_between(b, "E", 15, 17) & balanced(b, "E")
                                  & length_between(b, "S", "S", 4, 13)
                                  & length_between(b, "S", "H", 4, 13)
                                  & hcp_between(b, "S", 9, 14))

    def count(deals):
        return sum(f.code == "short_trump" for pbn in deals
                   for f in check(bid_board(Board(deal_hands(pbn), "LDY"))))

    before = count(deals)
    monkeypatch.setattr(eng, "advance_two", lambda *a, **k: ("P", "bug", None))
    assert count(deals) >= before + 50


def test_detects_wrong_shown_information(monkeypatch, baseline):
    """Bug: TCW X claims six spades (cf. GBB p.47, 'bal' written for 'bam')."""
    real = eng.sem_info

    def wrong(sem, lo):
        d = real(sem, lo)
        if "S" in d:
            d["S"] = (6, 13)
        return d

    monkeypatch.setattr(eng, "sem_info", wrong)
    assert flag_counts("TCW-A")["shown_info"] >= 10


def test_detects_game_never_bid(monkeypatch):
    """Bug: East-West never go beyond the invitation (game hands stop low)."""
    monkeypatch.setattr(eng, "west_uncontested", lambda h, sh: (
        ("2N", "bug", None) if h.hcp >= 8 + sh else ("P", "bug", None)))
    monkeypatch.setattr(eng, "east_rebid", lambda state, w: ("P", "bug", None))
    assert flag_counts("TCW-A")["too_low"] >= 20


def test_detects_reckless_game(monkeypatch):
    """Bug: West jumps to 3NT with any hand after interference."""
    monkeypatch.setattr(eng, "west_after_interference",
                        lambda state, h, sh: ("3N", "bug", None))
    assert flag_counts("LDY")["too_high"] >= 5


def test_detects_forcing_answer_passed(monkeypatch):
    """Seeded audit §2.1 bug: the asker passes a forcing (maximum) answer."""
    six_five = "N:AQ42.A7.K732.T64 KJ873.Q64.A95.Q9 .KJ983.Q4.AKJ872 T965.T52.JT86.53"
    clean = bid_board(Board(deal_hands(six_five), "TCW-B", weak_nt=True))
    assert not [f for f in check(clean) if f.code == "forcing_passed"]
    monkeypatch.setattr(eng, "_advancer_second", lambda *a, **k: ("P", "bug", None))
    st = bid_board(Board(deal_hands(six_five), "TCW-B", weak_nt=True))
    assert [f for f in check(st) if f.code == "forcing_passed"]
