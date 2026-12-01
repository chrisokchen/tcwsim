"""M3 dealer verification: exact theory vs simulation, conditioning, reproducibility."""

from itertools import permutations
from math import comb, sqrt

import numpy as np
import pytest

from tcwsim.deal.dealer import Dealer, balanced, hcp_between, length_between
from tcwsim.hand.evaluate import SUITS, deal_hands

TOTAL = comb(52, 13)


def exact_hcp_distribution() -> list[float]:
    """P(HCP = h) for one 13-card hand, by DP over the 16 honour cards."""
    # ways[k][h]: choose k honours with total h
    ways = [[0] * 41 for _ in range(17)]
    ways[0][0] = 1
    for value in [4, 3, 2, 1] * 4:
        for k in range(16, 0, -1):
            for h in range(40, value - 1, -1):
                ways[k][h] += ways[k - 1][h - value]
    probs = [0.0] * 38
    for k in range(14):
        for h in range(38):
            probs[h] += ways[k][h] * comb(36, 13 - k)
    return [p / TOTAL for p in probs]


def exact_pattern_probability(pattern: tuple[int, ...]) -> float:
    arrangements = len(set(permutations(pattern)))
    ways = 1
    for n in pattern:
        ways *= comb(13, n)
    return arrangements * ways / TOTAL


def test_exact_theory_sanity():
    p = exact_hcp_distribution()
    assert abs(sum(p) - 1) < 1e-12
    assert abs(sum(h * q for h, q in enumerate(p)) - 10) < 1e-9
    assert round(exact_pattern_probability((4, 4, 3, 2)), 4) == 0.2155
    assert round(exact_pattern_probability((5, 3, 3, 2)), 4) == 0.1552


@pytest.fixture(scope="module")
def sample():
    dealer = Dealer(seed=20261129, batch_size=50_000)
    hcp, lengths = [], []
    for batch in dealer.batches(100_000):
        hcp.append(batch.hcp.reshape(-1))
        lengths.append(batch.length.reshape(-1, 4))
    return np.concatenate(hcp), np.concatenate(lengths)


def _z(observed: int, n: int, p: float) -> float:
    return (observed / n - p) / sqrt(p * (1 - p) / n)


def test_hcp_distribution_matches_exact(sample):
    hcp, _ = sample
    n = len(hcp)
    exact = exact_hcp_distribution()
    counts = np.bincount(hcp, minlength=38)
    for h in range(26):  # cells with enough mass
        assert abs(_z(counts[h], n, exact[h])) < 4.5, h
    tvd = 0.5 * sum(abs(counts[h] / n - exact[h]) for h in range(38))
    assert tvd < 0.005


@pytest.mark.parametrize("pattern", [(4, 4, 3, 2), (5, 3, 3, 2), (5, 4, 3, 1), (5, 4, 2, 2),
                                     (4, 3, 3, 3), (6, 3, 2, 2), (4, 4, 4, 1), (5, 5, 2, 1)])
def test_shape_frequencies_match_exact(sample, pattern):
    _, lengths = sample
    sorted_l = -np.sort(-lengths, axis=1)
    observed = int(np.all(sorted_l == np.array(pattern), axis=1).sum())
    assert abs(_z(observed, len(sorted_l), exact_pattern_probability(pattern))) < 4.5


def test_features_agree_with_scalar_hand():
    dealer = Dealer(seed=7, batch_size=2_000)
    batch = next(dealer.batches(2_000))
    for i in range(len(batch)):
        hands = deal_hands(batch.pbn(i))
        for s_idx, seat in enumerate("NESW"):
            h = hands[seat]
            assert batch.hcp[i, s_idx] == h.hcp
            assert tuple(batch.length[i, s_idx]) == h.lengths
        cards = [s + r for h in hands.values() for s in SUITS for r in h.suits[s]]
        assert len(cards) == 52 and len(set(cards)) == 52


def test_conditioning_every_deal_satisfies():
    dealer = Dealer(seed=11, batch_size=20_000)

    def cond(b):
        return hcp_between(b, "E", 15, 17) & balanced(b, "E") & length_between(b, "S", "S", 5, 13)

    deals = dealer.deal(3_000, condition=cond)
    assert len(deals) == 3_000
    for d in deals:
        e, s = deal_hands(d)["E"], deal_hands(d)["S"]
        assert 15 <= e.hcp <= 17 and e.is_balanced and s.length("S") >= 5
    assert 0 < dealer.acceptance_rate < 0.05


def test_conditioning_is_unbiased():
    """Given East's HCP h, West's expected HCP is exactly (40 - h) / 3."""
    dealer = Dealer(seed=13, batch_size=50_000)
    w, expected = [], []
    for b in dealer.batches(40_000, condition=lambda b: hcp_between(b, "E", 15, 17)):
        w.append(b.hcp[:, 3])
        expected.append((40 - b.hcp[:, 1]) / 3)
    w, expected = np.concatenate(w), np.concatenate(expected)
    se = w.std() / sqrt(len(w))
    assert abs(w.mean() - expected.mean()) < 4 * se


def test_reproducible():
    assert Dealer(seed=99).deal(50) == Dealer(seed=99).deal(50)
    assert Dealer(seed=99).deal(50) != Dealer(seed=100).deal(50)
