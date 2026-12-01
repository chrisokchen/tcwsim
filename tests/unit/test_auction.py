import pytest

from tcwsim.bidding.auction import Auction, cheapest


def build(dealer: str, calls: str) -> Auction:
    a = Auction(dealer)
    for c in calls.split():
        a.add(c)
    return a


def test_legality_basics():
    a = build("E", "1N")
    assert a.legal("X") and a.legal("2C") and not a.legal("1C") and not a.legal("XX")
    a.add("X")  # South doubles East
    assert a.legal("XX")  # West redoubles partner's 1NT
    assert not a.legal("X")
    a.add("P")
    assert not a.legal("X")  # North cannot double own side's double


def test_end_and_contract_declarer():
    a = build("E", "1N X P 2C P 2H P P P")
    assert a.is_over()
    c = a.contract()
    assert (c.level, c.strain, c.doubled, c.declarer) == (2, "H", 0, "S")


def test_declarer_is_first_of_side_to_name_strain():
    # South bids 2♥ (artificial-or-not), North later bids 4♥: South declares.
    a = build("E", "1N 2H P 4H P P P")
    assert a.contract().declarer == "S"


def test_doubled_contract_and_redouble():
    a = build("E", "1N X P P P")
    c = a.contract()
    assert (c.level, c.strain, c.doubled, c.declarer) == (1, "N", 1, "E")
    b = build("E", "1N X XX P P P")
    assert b.contract().doubled == 2


def test_passed_out():
    a = build("N", "P P P P")
    assert a.is_over() and a.contract() is None


def test_illegal_add_raises():
    a = build("E", "1N")
    with pytest.raises(ValueError):
        a.add("1S")


def test_cheapest():
    assert cheapest("H", "2C") == "2H"
    assert cheapest("C", "2S") == "3C"
    assert cheapest("C", None) == "1C"


def test_table_format_memory_md():
    """Dealer East: row 1 starts with an empty North cell; last pass shown as '='."""
    a = build("E", "1N X P 2C P 2H P P P")
    rows = a.table()
    assert rows[0] == "| 次序 | 北 | 東 | 南 | 西 |"
    assert rows[2] == "| 1 |  | 1NT | X | P |"
    assert rows[3] == "| 2 | 2♣ | P | 2♥ | P |"
    assert rows[4] == "| 3 | P | = |  |  |"
