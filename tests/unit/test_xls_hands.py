"""Unit tests for the Hands-sheet helpers (no workbook needed)."""

import pytest

from tcwsim.io.writers import lin_line, pbn_game
from tcwsim.io.xls_hands import (
    dealer_of,
    normalise_holding,
    validate_deal,
    vulnerability_of,
)


@pytest.mark.parametrize("raw,expected", [
    ("AKT2", "AKT2"), ("8532", "8532"), ("A10 9", "AT9"), ("", ""), ("-", ""),
    ("2KA", "AK2"), ("q j 4", "QJ4"),
])
def test_normalise_holding(raw, expected):
    assert normalise_holding(raw) == expected


def test_board_conventions():
    assert [dealer_of(b) for b in (1, 2, 3, 4, 5, 17)] == list("NESWNN")
    assert [vulnerability_of(b) for b in (1, 2, 3, 4, 5, 8, 13, 16, 17)] == [
        "None", "NS", "EW", "All", "NS", "None", "All", "EW", "None"]


BOARD1 = {
    "N": {"S": "K94", "H": "AKT2", "D": "K93", "C": "AK9"},
    "E": {"S": "J8752", "H": "75", "D": "J2", "C": "T863"},
    "S": {"S": "QT3", "H": "Q8", "D": "AQT854", "C": "52"},
    "W": {"S": "A6", "H": "J9643", "D": "76", "C": "QJ74"},
}


def test_validate_deal_ok():
    assert validate_deal(BOARD1) == []


def test_validate_deal_detects_duplicate_and_count():
    bad = {k: dict(v) for k, v in BOARD1.items()}
    bad["W"]["S"] = "AK6"
    problems = validate_deal(bad)
    assert any("SK 重複" in p for p in problems)
    assert any("W 有 14 張" in p for p in problems)


def test_repair_unique_gap():
    from tcwsim.io.xls_hands import repair_single_short_hand

    hands = {k: dict(v) for k, v in BOARD1.items()}
    hands["W"]["C"] = ""  # data-entry gap: West's clubs missing
    assert repair_single_short_hand(hands)
    assert hands["W"]["C"] == "QJ74" and validate_deal(hands) == []


def test_repair_refuses_ambiguous_gap():
    from tcwsim.io.xls_hands import repair_single_short_hand

    hands = {k: dict(v) for k, v in BOARD1.items()}
    hands["W"]["C"] = ""
    hands["E"]["C"] = "T86"  # two seats short -> not unique
    assert not repair_single_short_hand(hands)


def test_pbn_and_lin_roundtrip():
    from endplay.parsers import pbn as pbn_parser

    deal = "N:K94.AKT2.K93.AK9 J8752.75.J2.T863 QT3.Q8.AQT854.52 A6.J9643.76.QJ74"
    text = pbn_game(event="t", date="2021.??.??", board=1, deal=deal)
    boards = pbn_parser.loads(text)
    assert boards[0].deal.to_pbn() == deal
    # LIN: dealer digit (3 = North) then hands South, West, North, East
    from endplay.parsers import lin as lin_parser

    line = lin_line(1, deal)
    assert "md|3SQT3HQ8DAQT854C52,SA6HJ9643D76CQJ74,SK94HAKT2DK93CAK9,SJ8752H75DJ2CT863|" in line
    assert lin_parser.loads(line)[0].deal.to_pbn() == deal
