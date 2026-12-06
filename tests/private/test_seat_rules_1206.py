"""Seat and vulnerability rules of a real private definition (private; D2/D3,
2026-12-06): each case gives hands, dealer and vulnerability and the whole
uninterfered auction, which must also be scorable in strict mode."""

from __future__ import annotations

import pytest

from tcwsim.engine.hand import Hand
from tcwsim.engine.system import DefinitionBidder
from tcwsim.engine.uninterfered import bid_table
from tcwsim.report import records as R

pytestmark = [pytest.mark.private, pytest.mark.needs_bbdsl]

STRONG = "AKQJ.A.A.AKQJT98"        # 東西全程 Pass，牌不影響叫牌


@pytest.fixture(scope="module")
def pack(private, cases):
    c = cases["seat_1206"]
    return c, DefinitionBidder.load(private / cases["definitions"][c["definition"]])


def test_seat_and_vulnerability_cases(pack):
    c, bidder = pack
    for case in c["cases"]:
        hands = {s: Hand.from_pbn(case.get(s, c["weak"] if s in "NS" else STRONG))
                 for s in "NESW"}
        t = bid_table(hands, bidder, case["dealer"], case["vul"])
        assert " ".join(t.calls) == case["calls"], (case["why"], t.calls, t.skipped)
        assert t.state in (R.DONE, R.FALLBACK_DONE), (case["why"], t.state, t.reason, t.skipped)
