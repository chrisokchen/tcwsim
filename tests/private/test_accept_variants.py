"""R1-4: versions of a system that differ only in the opener's acceptance of an
invitational raise really bid differently (private case pack).

Each case gives North's hand by points, South's hand by raise, and the opener's
expected rebid in every version (``cases.json`` → ``accept_variants``); East-West
pass. Comparing file hashes is not enough: a renamed system or a comment also
changes the hash.
"""

from __future__ import annotations

import pytest

pytestmark = [pytest.mark.private, pytest.mark.needs_bbdsl]
core = pytest.importorskip("tcwsim.audit.core")

SUITS = core.SUITS
ORDER = "AKQJT98765432"


def parse(txt):
    return [list(p) if p != "-" else [] for p in txt.split()]


def deal(north, south):
    n, s = parse(north), parse(south)
    used = {(i, c) for h in (n, s) for i, cards in enumerate(h) for c in cards}
    assert len(used) == 26, "north and south share a card"
    rest = [(i, c) for i in range(4) for c in ORDER if (i, c) not in used]
    e = [[c for i, c in rest[:13] if i == k] for k in range(4)]
    w = [[c for i, c in rest[13:] if i == k] for k in range(4)]

    def hand(p):
        hcp = sum({"A": 4, "K": 3, "Q": 2, "J": 1}.get(c, 0) for v in p for c in v)
        return core.se.BridgeHand(hcp=hcp, **dict(zip(SUITS, p, strict=True)))
    return core.se.Deal(north=hand(n), east=hand(e), south=hand(s), west=hand(w))


@pytest.fixture(scope="module")
def case(cases):
    return cases["accept_variants"]


@pytest.fixture(scope="module")
def docs(private, case):
    return {k: core.load(private / f) for k, f in case["files"].items()}


def test_opener_rebid_by_version(docs, case):
    versions = list(case["files"])
    checked = 0
    for raise_, by_points in case["expect"].items():
        for points, want in by_points.items():
            d = deal(case["north"][points], case["south"][raise_])
            got = []
            for v in versions:
                calls = [s.bid for s in core.se.simulate_deal(docs[v], deal=d, dealer="N").auction]
                assert calls[:3] == [case["opening"], "Pass", raise_], (v, points, calls)
                got.append("P" if calls[4] == "Pass" else calls[4])
            assert got == want, (raise_, points, got)
            checked += 1
    assert checked > 0
