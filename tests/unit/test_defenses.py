"""Golden tests for the entry action of every defence (M5).

The first four hands are South's hands from TCW v1.1 §19.5 examples 36-39.
"""

import pytest

from tcwsim.hand.evaluate import Hand
from tcwsim.systems.defenses import ALL, BY_CODE, Context

NV = Context(vulnerable=False)

#              hand                  NAT    AST    BRZ    CAP    DONT   LDY    MLD   RIP    SUC    TCW
GOLDEN = [
    ("KQ954.AT83.7.J62",   "2S", "2D", "2H", "2D", "2H", "2C", "2C", "2C", "2C", "X"),   # 例36
    ("AJ83.KQT76.4.952",   "2H", "2D", "2H", "2D", "2H", "2C", "2C", "2C", "2C", "X"),   # 例37
    ("KJT85.6.AQ94.J73",   "2S", "2D", "2S", "2S", "2S", "2S", "2S", "2H", "2N", "X"),  # 例38
    ("5.KJ94.AQT83.762",   "2D", "2C", "2D", "2H", "2D", "2D", "P", "2C", "2S", "2D"),   # 例39
    ("AQ7.KJ3.KQ84.Q92",   "X", "X", "P", "X", "P", "X", "X", "P", "X", "P"),            # 16 bal
    ("7.KQT9754.A3.952",   "2H", "2H", "X", "2C", "X", "2H", "2D", "2D", "2D", "3H"),    # 7♥ 10
    ("2.QJ7.K4.AKJ9862",   "2C", "3C", "X", "3C", "X", "3C", "3C", "X", "2S", "3C"),     # 6♣ good
]
CODES = ["NAT", "AST", "BRZ", "CAP", "DONT", "LDY", "MLD", "RIP", "SUC", "TCW-A"]


@pytest.mark.parametrize("row", GOLDEN, ids=[g[0] for g in GOLDEN])
def test_golden_entry(row):
    hand = Hand.from_pbn(row[0])
    got = {code: BY_CODE[code].choose(hand, NV) for code in CODES}
    assert got == dict(zip(CODES, row[1:]))


@pytest.mark.parametrize("pbn,expected", [
    ("5.KT94.AQT83.762", "P"),      # ♥4 with only K (no 兩大牌) -> no 2♦
    ("AKT854.7.Q963.82", "2S"),     # good 6♠ + 4♦ -> 2♠
    ("T98654.7.AQ63.K2", "X"),      # poor 6♠ + 4♦ -> X
    ("KQ86.7.AJ953.852", "X"),      # ♠4 (兩大牌) + ♦5 -> X
    ("8642.7.AJ953.KQ5", "P"),      # ♠4 without 兩大牌 + ♦5 -> no X
    ("8642.7.AJ9532.KQ", "X"),      # ♠4 + ♦6 -> X
    ("AKJ95.Q8.K73.J42", "P"),      # five-card one-suiter: TCW passes
])
def test_tcw_discipline(pbn, expected):
    assert BY_CODE["TCW-A"].choose(Hand.from_pbn(pbn), NV) == expected


def test_thresholds_vulnerability_and_balancing():
    h = Hand.from_pbn("KQ954.A983.7.862")  # 9 HCP, 5-4 majors
    tcw = BY_CODE["TCW-A"]
    assert tcw.choose(h, Context(vulnerable=False)) == "X"
    assert tcw.choose(h, Context(vulnerable=True)) == "P"  # needs 11 vulnerable
    assert tcw.choose(h, Context(vulnerable=True, balancing=True)) == "X"  # 11 - 2


def test_every_defence_ends_with_pass_and_has_unique_code():
    assert len({d.code for d in ALL}) == len(ALL)
    for d in ALL:
        assert d.rules[-1].call == "P"


def test_every_entry_call_has_semantics():
    from tcwsim.systems.defenses import VARIANTS
    from tcwsim.systems.semantics import SEMANTICS

    for d in ALL + VARIANTS:
        for r in d.rules:
            if r.call != "P":
                assert r.call in SEMANTICS[d.code], (d.code, r.call)
