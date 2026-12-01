"""M6 engine: golden auctions (TCW v1.1 examples 36-39) and legality in bulk."""

import random

import pytest

from tcwsim.bidding.engine import Board, bid_board, consistency_violations
from tcwsim.deal.dealer import Dealer, balanced, hcp_between
from tcwsim.hand.evaluate import SUITS, Hand, deal_hands
from tcwsim.systems.defenses import ALL

RANKS = "AKQJT98765432"


def complete_deal(north: str, south: str, weak_nt: bool, rng: random.Random):
    """Random East-West hands for given North/South, East a 1NT opener."""
    used = {s + r for hand in (north, south) for s, part in zip(SUITS, hand.split("."))
            for r in part}
    rest = [s + r for s in SUITS for r in RANKS if s + r not in used]
    lo, hi = (12, 14) if weak_nt else (15, 17)
    while True:
        rng.shuffle(rest)
        e, w = rest[:13], rest[13:]

        def pbn(cards):
            return ".".join("".join(r for r in RANKS if s + r in cards) for s in SUITS)

        east, west = Hand.from_pbn(pbn(e)), Hand.from_pbn(pbn(w))
        if lo <= east.hcp <= hi and east.is_balanced:
            return {"N": Hand.from_pbn(north), "S": Hand.from_pbn(south), "E": east, "W": west}


# (south, north, weak_nt, expected North-South calls in order) — TCW v1.1 §19.5
EXAMPLES = [
    ("KQ954.AT83.7.J62", "7.Q942.K8532.T74", False, ["X", "2C", "2H", "P"]),  # 例36
    ("AJ83.KQT76.4.952", "Q95.J842.A763.83", False, ["X", "2H", "P"]),  # 例37
    ("KJT85.6.AQ94.J73", "Q4.AJ95.K82.KT64", True, ["X", "P"]),  # 例38
    ("5.KJ94.AQT83.762", "A9642.Q83.J5.K95", False, ["2D", "2H", "P"]),  # 例39
]


@pytest.mark.parametrize("south,north,weak,expected", EXAMPLES, ids=["36", "37", "38", "39"])
@pytest.mark.parametrize("code", ["TCW-A", "TCW-B"])
def test_tcw_examples(code, south, north, weak, expected):
    """v1.1 examples assume passive opponents: East opens 1NT, East-West pass after."""
    rng = random.Random(1129)
    for _ in range(20):  # several East-West completions: result must not depend on them
        hands = complete_deal(north, south, weak, rng)
        st = bid_board(Board(hands, code, weak_nt=weak, passive_ew=True))
        ns = [s.call for s in st.steps if s.seat in "NS"]
        assert ns == expected, [f"{s.seat}:{s.call} {s.reason}" for s in st.steps]
        assert not st.illegal


def test_bulk_legality_and_consistency():
    dealer = Dealer(seed=31)
    deals = dealer.deal(300, lambda b: hcp_between(b, "E", 15, 17) & balanced(b, "E"))
    for d in ALL:
        for pbn in deals:
            st = bid_board(Board(deal_hands(pbn), d.code))
            assert not st.illegal, st.illegal
            assert st.auction.is_over()
            assert st.auction.calls[0] == "1N"
            assert not st.inconsistent, st.inconsistent
            assert not consistency_violations(st), consistency_violations(st)


def test_tcw12_resolves_by_notrump_strength():
    """TCW v1.2 = TCW-C against a strong notrump, TCW-CS1 against a weak one."""
    for weak, lo, hi, twin in ((False, 15, 17, "TCW-C"), (True, 12, 14, "TCW-CS1")):
        deals = Dealer(seed=55).deal(
            300, lambda b, lo=lo, hi=hi: hcp_between(b, "E", lo, hi) & balanced(b, "E"))
        for pbn in deals:
            a = bid_board(Board(deal_hands(pbn), "TCW-12", weak_nt=weak))
            b = bid_board(Board(deal_hands(pbn), twin, weak_nt=weak))
            assert a.auction.calls == b.auction.calls
            assert not a.illegal and not consistency_violations(a)


V12_WEAK = [
    # v1.1 例 38's South hand under v1.2 (weak NT): ♠+♦ now bids 2♠
    ("KJT85.6.AQ94.J73", "Q4.AJ95.K82.KT64"),
    # new example: 16 balanced doubles a weak notrump for penalty; partner passes
    ("AQ7.KJ3.KQ84.Q92", "J965.T72.A63.K84"),
]


@pytest.mark.parametrize("south,north", V12_WEAK)
def test_tcw12_weak_examples_print(south, north, capsys):
    rng = random.Random(1129)
    hands = complete_deal(north, south, True, rng)
    st = bid_board(Board(hands, "TCW-12", weak_nt=True, passive_ew=True))
    assert not st.illegal and not consistency_violations(st)
    with capsys.disabled():
        print("\n", south, north, [f"{s.seat}:{s.call} {s.reason}" for s in st.steps])
