"""Scoring tests against the Law 77 tables and well-known values."""

import itertools

import pytest
from endplay.types import Contract, Denom, Penalty, Player, Vul

from tcwsim.dd.score import contract_score, imps

KNOWN = [
    # (level, strain, doubled, vul, tricks, score)
    (1, "N", 0, False, 7, 90),
    (1, "N", 1, False, 7, 180),  # 1NTX made (TCW review §4.3)
    (1, "N", 1, False, 6, -100),
    (1, "N", 1, True, 6, -200),
    (2, "S", 0, False, 8, 110),
    (2, "S", 1, False, 8, 470),  # doubled into game
    (3, "N", 0, False, 9, 400),
    (3, "N", 0, True, 9, 600),
    (3, "N", 0, True, 10, 630),
    (4, "H", 0, False, 10, 420),
    (4, "S", 0, True, 10, 620),
    (5, "C", 0, False, 11, 400),
    (5, "D", 0, True, 11, 600),
    (6, "S", 0, False, 12, 980),
    (6, "N", 0, True, 12, 1440),
    (7, "N", 0, True, 13, 2220),
    (7, "C", 0, False, 13, 1440),
    (4, "S", 2, True, 10, 1080),
    (1, "C", 2, False, 7, 230),
    (2, "H", 1, True, 9, 870),
    (3, "N", 0, False, 6, -150),
    (3, "N", 1, False, 6, -500),
    (3, "N", 1, True, 6, -800),
    (4, "S", 1, False, 6, -800),
    (4, "S", 1, True, 6, -1100),
    (4, "S", 2, True, 6, -2200),
    (7, "N", 1, False, 0, -3500),
    (7, "N", 1, True, 0, -3800),
    (7, "N", 0, True, 0, -1300),
]


@pytest.mark.parametrize("level,strain,dbl,vul,tricks,expected", KNOWN)
def test_known_scores(level, strain, dbl, vul, tricks, expected):
    assert contract_score(level, strain, dbl, vul, tricks) == expected


_DENOM = {"C": Denom.clubs, "D": Denom.diamonds, "H": Denom.hearts, "S": Denom.spades,
          "N": Denom.nt}
_PEN = {0: Penalty.passed, 1: Penalty.doubled, 2: Penalty.redoubled}


def test_matches_endplay_exhaustively():
    """Every contract, doubling, vulnerability and trick count vs endplay's scorer."""
    for level, strain, dbl, vul, tricks in itertools.product(
        range(1, 8), "CDHSN", (0, 1, 2), (False, True), range(14)
    ):
        c = Contract(level=level, denom=_DENOM[strain], declarer=Player.north,
                     penalty=_PEN[dbl], result=tricks - level - 6)
        ref = c.score(Vul.ns if vul else Vul.none)
        assert contract_score(level, strain, dbl, vul, tricks) == ref, (level, strain, dbl, vul,
                                                                         tricks)


@pytest.mark.parametrize("diff,expected", [
    (0, 0), (10, 0), (20, 1), (49, 1), (50, 2), (90, 3), (420, 9), (430, 10), (500, 11),
    (620, 12), (750, 13), (1100, 15), (3999, 23), (4000, 24), (9000, 24), (-430, -10),
])
def test_imps(diff, expected):
    assert imps(diff) == expected
