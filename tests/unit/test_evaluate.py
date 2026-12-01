"""M4 hand evaluation and shown-information model."""

import pytest

from tcwsim.hand.evaluate import Hand, Shown, deal_hands


@pytest.mark.parametrize("pbn,hcp,pattern,bal,ltc,controls", [
    # v1.1 §3.5 LTC examples (4 and 8 losers)
    ("AKJ75.KQ863.6.A4", 17, (5, 5, 2, 1), False, 4, 6),
    ("Q84.A7.9853.KJ62", 10, (4, 4, 3, 2), True, 8, 3),
    # AK7=1, KJ3=2, Q72=2, 963=3
    ("AK74.KJ3.Q72.963", 13, (4, 3, 3, 3), True, 8, 4),
    # KQJ=1, A87=2, J98=3, singleton 9=1
    ("KQJT2.A87.J983.9", 11, (5, 4, 3, 1), False, 7, 3),
    # singleton A=0, KQ doubleton counts only K -> 1, AKQ=0, void=0
    ("A.KQ.AKQJT98765.", 19, (10, 2, 1, 0), False, 1, 6),
    # singleton Q=1, Q2=2, Q32=2, Q76=2
    ("Q.Q2.Q32.Q765432", 8, (7, 3, 2, 1), False, 7, 0),
])
def test_hand_metrics(pbn, hcp, pattern, bal, ltc, controls):
    h = Hand.from_pbn(pbn)
    assert (h.hcp, h.pattern, h.is_balanced, h.losing_tricks, h.controls) == (
        hcp, pattern, bal, ltc, controls)


def test_bad_hand_rejected():
    with pytest.raises(ValueError):
        Hand.from_pbn("AK.Q.J")
    with pytest.raises(ValueError):
        Hand.from_pbn("AKQ.J.T.9")


def test_deal_hands_any_first_seat():
    d = deal_hands("N:K94.AKT2.K93.AK9 J8752.75.J2.T863 QT3.Q8.AQT854.52 A6.J9643.76.QJ74")
    assert d["N"].hcp == 20 and d["W"].hcp == 8 and sum(h.hcp for h in d.values()) == 40
    e = deal_hands("E:J8752.75.J2.T863 QT3.Q8.AQT854.52 A6.J9643.76.QJ74 K94.AKT2.K93.AK9")
    assert e["N"].suits == d["N"].suits


def test_shown_narrow_and_consistency():
    s = Shown().narrow(hcp=(15, 17)).narrow(S=(5, 13), H=(4, 13))
    assert s.hcp == (15, 17) and s.length["S"] == (5, 13)
    assert s.consistent_with(Hand.from_pbn("AKJ75.KQ86.Q3.42")) == []
    assert s.consistent_with(Hand.from_pbn("AKJ7.KQ86.Q32.42"))  # only 4 spades
    with pytest.raises(ValueError):
        s.narrow(hcp=(10, 12))
    with pytest.raises(ValueError):
        Shown().narrow(S=(6, 13), H=(6, 13), D=(2, 13))  # 14 cards minimum
