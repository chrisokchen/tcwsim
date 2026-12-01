"""M9 / M10: IMP vectorisation, A/A and symmetry, bootstrap coverage, opening rate."""

import numpy as np

from tcwsim.dd.score import imps
from tcwsim.stats.paired import imp_array, nt_opening_rate, paired


def test_imp_array_matches_scalar():
    diffs = np.arange(-5000, 5001, 10)
    assert list(imp_array(diffs)) == [imps(int(d)) for d in diffs]


def test_aa_and_symmetry():
    rng = np.random.default_rng(1)
    a = rng.integers(-800, 800, size=500) * 10
    b = rng.integers(-800, 800, size=500) * 10
    same = paired(a, a, rng)
    assert same.mean == 0 and same.differ == 0
    assert paired(a, b, rng).mean == -paired(b, a, rng).mean


def test_bootstrap_interval_coverage():
    """95% intervals should cover the true mean roughly 95% of the time."""
    rng = np.random.default_rng(2)
    swings = np.array([-430, -50, 0, 0, 0, 0, 0, 50, 140, 620])  # NS score differences
    true_mean = imp_array(swings).mean()
    covered = 0
    for _ in range(200):
        d = rng.choice(swings, size=400)
        r = paired(d, np.zeros_like(d), rng, n_boot=500)
        covered += r.lo <= true_mean <= r.hi
    assert 0.88 <= covered / 200 <= 0.99


def test_nt_opening_rate_plausible():
    strong = nt_opening_rate(15, 17, n=100_000)
    weak = nt_opening_rate(12, 14, n=100_000)
    assert 0.08 < strong < 0.16  # roughly one board in eight
    assert weak > strong
