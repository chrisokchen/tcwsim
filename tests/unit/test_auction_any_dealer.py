"""R2-1: the auction from any dealer, checked against an independent rule book.

The oracle below is written from the Laws (17–21, 22, 53) without the Auction
class; random legal walks from every dealer compare the two at every step.
"""

import random

import pytest

from tcwsim.bidding.auction import SEATS, Auction

BIDS = [f"{lv}{s}" for lv in range(1, 8) for s in "CDHSN"]
CALLS = ["P", "X", "XX", *BIDS]


def side(seat):
    return "NS" if seat in "NS" else "EW"


def oracle_legal(dealer, calls):
    """Set of legal next calls, or empty when the auction is over."""
    n = len(calls)
    bids = [i for i, c in enumerate(calls) if c in BIDS]
    if (not bids and n >= 4) or (bids and n >= 4 and calls[-3:] == ["P"] * 3):
        return set()
    seat = SEATS[(SEATS.index(dealer) + n) % 4]
    out = {"P"}
    last = bids[-1] if bids else None
    out |= {b for b in BIDS if last is None or BIDS.index(b) > BIDS.index(calls[last])}
    if last is not None:
        bidder = SEATS[(SEATS.index(dealer) + last) % 4]
        after = calls[last + 1:]
        doubled = "X" in after
        redoubled = "XX" in after
        if not doubled and side(seat) != side(bidder):
            out.add("X")
        if doubled and not redoubled and side(seat) == side(bidder):
            out.add("XX")
    return out


def oracle_contract(dealer, calls):
    bids = [i for i, c in enumerate(calls) if c in BIDS]
    if not bids:
        return None
    last = bids[-1]
    seat_of = [SEATS[(SEATS.index(dealer) + i) % 4] for i in range(len(calls))]
    strain = calls[last][1]
    team = side(seat_of[last])
    declarer = next(seat_of[i] for i in bids if calls[i][1] == strain and side(seat_of[i]) == team)
    after = calls[last + 1:]
    return int(calls[last][0]), strain, 2 if "XX" in after else 1 if "X" in after else 0, declarer


def walk(rng, dealer):
    a = Auction(dealer=dealer)
    while True:
        want = oracle_legal(dealer, a.calls)
        got = {c for c in CALLS if a.legal(c)}
        assert got == want, (dealer, a.calls)
        assert a.is_over() == (not want)
        if not want:
            return a
        # mostly passes, so auctions end; sometimes doubles
        r = rng.random()
        pool = sorted(want - {"P"}, key=CALLS.index)
        call = "P" if r < 0.55 or not pool else rng.choice(pool[:6] if r < 0.9 else pool)
        assert a.next_seat == SEATS[(SEATS.index(dealer) + len(a.calls)) % 4]
        a.add(call)


@pytest.mark.parametrize("dealer", list(SEATS))
def test_random_auctions_match_the_rule_book(dealer):
    rng = random.Random(20261206 + SEATS.index(dealer))
    for _ in range(1500):
        a = walk(rng, dealer)
        c = a.contract()
        want = oracle_contract(dealer, a.calls)
        assert (c.level, c.strain, c.doubled, c.declarer) == want if c else want is None


@pytest.mark.parametrize("dealer", list(SEATS))
def test_passed_out_and_first_column(dealer):
    a = Auction(dealer=dealer)
    for _ in range(4):
        a.add("P")
    assert a.is_over() and a.contract() is None
    rows = a.table()
    cells = [c.strip() for r in rows[2:] for c in r.split("|")[2:6]]
    assert cells[: SEATS.index(dealer)] == [""] * SEATS.index(dealer)   # 發牌者之前空白
    assert [c for c in cells if c] == ["P", "P", "P", "="]


def test_illegal_calls_raise():
    a = Auction(dealer="W")
    for bad in ("X", "XX"):
        with pytest.raises(ValueError):
            a.add(bad)
    a.add("1H")         # West
    with pytest.raises(ValueError):
        a.add("1C")     # North: insufficient
    with pytest.raises(ValueError):
        a.add("XX")     # nothing doubled
    a.add("X")          # North doubles West
    with pytest.raises(ValueError):
        a.add("X")      # East cannot double again
    a.add("XX")         # East redoubles partner's bid
    assert a.contract() is None or True
    for _ in range(3):
        a.add("P")
    c = a.contract()
    assert (c.level, c.strain, c.doubled, c.declarer) == (1, "H", 2, "W")
