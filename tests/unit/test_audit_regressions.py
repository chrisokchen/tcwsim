"""Regression tests from the Astra62 audit of 2026-11-29 (1129chk-GBBimplement_auditByAstra62.md).

§2.1 a forcing artificial answer to TCW 2♣/2♦–2NT was passed as if it were a minimum;
§2.2 East read West's hidden strength to decide whether West's 3M was forcing;
§2.3 a simple preference for partner's minor was bid one level higher.
"""

import random

import pytest

from tcwsim.bidding.engine import Board, bid_board
from tcwsim.deal.dealer import Dealer, balanced, hcp_between
from tcwsim.hand.evaluate import deal_hands
from tcwsim.sanity.checker import check
from tcwsim.systems.defenses import ALL
from tests.unit.test_engine import complete_deal

# §2.1 — East deals and opens a weak 1NT, nobody vulnerable (PBN: N E S W)
SIX_FIVE = "N:AQ42.A7.K732.T64 KJ873.Q64.A95.Q9 .KJ983.Q4.AKJ872 T965.T52.JT86.53"


@pytest.mark.parametrize("code", ["TCW-A", "TCW-B", "TCW-C", "TCW-12"])
def test_high_answer_to_2nt_ask_is_not_passed(code):
    st = bid_board(Board(deal_hands(SIX_FIVE), code, weak_nt=True))
    calls = st.auction.calls
    assert calls[:4] == ["1N", "2C", "P", "2N"], calls
    assert calls[5] in ("3D", "3N")  # B: 3♦ = maximum, ♣ longer; A: both suits 5+
    c = st.auction.contract()
    assert c.declarer in "NS"
    game = {"N": 3, "H": 4, "S": 4, "C": 5, "D": 5}
    assert c.level >= game[c.strain] or c.strain in "CD" and c.level == 4, str(c)
    assert not [f for f in check(st) if f.code == "forcing_passed"]


def _swap(pbn: str, a: str, b: str, rng: random.Random) -> str | None:
    """Swap one random card between seats a and b (same suit keeps shapes)."""
    order = "NESW"
    parts = {s: [list(x) for x in pbn[2:].split(" ")[order.index(s)].split(".")] for s in order}
    suits = [k for k in range(4) if parts[a][k] and parts[b][k]]
    if not suits:
        return None
    k = rng.choice(suits)
    ca, cb = rng.choice(parts[a][k]), rng.choice(parts[b][k])
    parts[a][k].remove(ca)
    parts[b][k].remove(cb)
    parts[a][k].append(cb)
    parts[b][k].append(ca)
    ranks = "AKQJT98765432"
    for s in (a, b):
        parts[s][k].sort(key=ranks.index)
    return "N:" + " ".join(".".join("".join(x) for x in parts[s]) for s in order)


def test_east_does_not_read_wests_hidden_hand():
    """Same East hand and same public auction -> same East call (§2.2).

    Cards are swapped between North and West, whom East cannot see; whenever the
    auction up to West's call is unchanged, East's next call must be unchanged too."""
    rng = random.Random(7)
    deals = Dealer(seed=70).deal(3000, lambda b: hcp_between(b, "E", 15, 17) & balanced(b, "E"))
    tested = 0
    for pbn in deals:
        st = bid_board(Board(deal_hands(pbn), "TCW-A"))
        calls = st.auction.calls
        if len(calls) < 5 or calls[1] in ("P", "X") or calls[2] == "P":
            continue
        for _ in range(6):
            other = _swap(pbn, "N", "W", rng)
            if other is None:
                continue
            st2 = bid_board(Board(deal_hands(other), "TCW-A"))
            if st2.auction.calls[:4] == calls[:4]:
                tested += 1
                assert st2.auction.calls[4] == calls[4], (pbn, other, calls, st2.auction.calls)
    assert tested > 50


def test_west_three_level_new_suit_is_forcing():
    deals = Dealer(seed=71).deal(2000, lambda b: hcp_between(b, "E", 15, 17) & balanced(b, "E"))
    seen = 0
    for d in ALL:
        for pbn in deals[:400]:
            st = bid_board(Board(deal_hands(pbn), d.code))
            c = st.auction.calls
            if len(c) > 4 and c[1] not in ("P", "X") and c[2][0] == "3" and c[2][1] != "N":
                seen += 1
                assert st.hand("W").hcp >= 10, c
                if c[3] == "P":
                    assert c[4] != "P", c
    assert seen > 0


# §2.3 — South 2♦ (♦ + ♥), West passes; North has a plain preference for ♦
SOUTH_2D = "75.AJ943.J9876.A"


@pytest.mark.parametrize("north,expected", [
    ("K863.62.KQT.KT43", "P"),  # three diamonds: preference = pass
    ("K863.6.KQT2.KT43", "3D"),  # four diamonds: pre-emptive raise (TCW §16.2.4)
    ("K863.Q62.KT2.KT4", "2H"),  # 3-3: equal length chooses ♥
])
def test_preference_for_partners_minor(north, expected):
    rng = random.Random(3)
    for _ in range(10):
        hands = complete_deal(north, SOUTH_2D, False, rng)
        st = bid_board(Board(hands, "TCW-A", passive_ew=True))
        assert st.auction.calls[:3] == ["1N", "2D", "P"], st.auction.calls
        assert st.auction.calls[3] == expected, [f"{s.seat}:{s.call} {s.reason}" for s in st.steps]


def test_minor_raises_need_four_cards_in_bulk():
    """Advancer raising partner's 2♣/2♦ (two-suited) to 3 holds 4+ of it."""
    deals = Dealer(seed=72).deal(3000, lambda b: hcp_between(b, "E", 15, 17) & balanced(b, "E"))
    for d in ALL:
        for pbn in deals:
            st = bid_board(Board(deal_hands(pbn), d.code))
            c = st.auction.calls
            if st.sem is None or st.sem.kind != "two" or st.over != "S" or len(c) < 4:
                continue
            if c[1] in ("2C", "2D") and c[2] == "P" and c[3] == f"3{c[1][1]}":
                assert st.hand("N").length(c[1][1]) >= 4, (d.code, pbn, c)


def test_unfinished_auction_is_marked():
    st = bid_board(Board(deal_hands(SIX_FIVE), "TCW-A"), max_calls=1)
    assert st.status == "overlimit"
    assert any(f.code == "overlimit" for f in check(st))


def test_dealer_acceptance_independent_of_request():
    cond = lambda b: hcp_between(b, "E", 15, 17) & balanced(b, "E")
    rates = []
    for want in (1, 10, 100):
        d = Dealer(seed=1201)
        d.deal(want, cond)
        rates.append(d.acceptance_rate)
        assert d.emitted == want
    assert rates[0] == rates[1] == rates[2] > 0.04


def test_signoff_status_from_register():
    from tcwsim.systems.entry_report import signoff_status

    signed = "低花 4-4 的 ♥ 雙套：叫 2♦（原文未定，暫定）。"
    assert signoff_status(signed + "【已簽核 2026-11-29】") == "同意（2026-11-29）"
    assert signoff_status(signed.replace("2♦", "2♣") + "【已簽核 2026-11-29】") == "文字已改，需重簽"
    assert signoff_status("新作法。【待簽核】") == "待決"
    assert signoff_status("新作法。【退回 2026-12-01】") == "退回"


def test_ladder_continues_over_their_bid():
    """Audit §3: (1NT)-X-(2♦ transfer)-X asks for the second suit; the doubler passes
    for penalty when that suit is the one they bid (TCW §16.2.3)."""
    from tcwsim.bidding.engine import second_suit

    deals = Dealer(seed=73).deal(4000, lambda b: hcp_between(b, "E", 15, 17) & balanced(b, "E"))
    seen = 0
    for pbn in deals:
        st = bid_board(Board(deal_hands(pbn), "TCW-12"))
        c = st.auction.calls
        if c[1] == "X" and c[2] in ("2C", "2D", "2H") and len(c) > 5 and c[3] == "X" and c[4] == "P":
            seen += 1
            s2 = second_suit(st.hand("S"), "S", ("H", "D", "C"))
            assert (c[5] == "P") == (s2 == c[2][1]), (pbn, c)
            assert st.hand("N").length("S") <= 2
    assert seen > 5
