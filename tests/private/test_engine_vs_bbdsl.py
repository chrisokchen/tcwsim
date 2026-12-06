"""First layer of the situation engine equals bbDsl's simulator on a real private
definition (private; plan R1-5): deals until North has opened 1H or 1S often enough."""

from __future__ import annotations

import pytest

from tcwsim.audit import core
from tcwsim.engine import situation as S
from tcwsim.engine.hand import SUIT_NAME, SUITS, Hand
from tcwsim.engine.system import DefinitionBidder

pytestmark = [pytest.mark.private, pytest.mark.slow, pytest.mark.needs_bbdsl]


def test_first_layer_equals_bbdsl(private, cases):
    c = cases["engine_vs_bbdsl"]
    ns = DefinitionBidder.load(private / cases["definitions"][c["definition"]])
    se = core.se
    opened = seed = 0
    while opened < c["opened"]:
        d = se.generate_deal(seed=seed)
        seed += 1
        hands = {k: Hand({s: "".join(getattr(getattr(d, n), SUIT_NAME[s])) for s in SUITS})
                 for k, n in zip("NESW", ("north", "east", "south", "west"))}
        want = [("P" if x.bid == "Pass" else x.bid.replace("NT", "N"))
                for x in se.simulate_deal(ns.doc, deal=d, dealer="N").auction]
        got = S.bid_board(hands, ns, 1)
        assert got.calls == want, (seed, want, got.calls)
        opened += got.calls[0] in ("1H", "1S")
