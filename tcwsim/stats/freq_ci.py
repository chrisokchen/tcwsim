"""Experiment statistics (PRD §9.2-9.4, plan R1-2).

Units
  per occurrence  mean board value over the boards that meet the condition
                  (situation studies report this)
  per 24 boards   24 x (occurrences / natural boards) x per-occurrence mean

The resampling unit is the board: a board's four vulnerabilities, and the several
candidates tried on the same board, stay together. When the occurrence rate is
itself a sample estimate from an independent pool, its binomial error is added by
drawing the rate together with the board means (as ``paired.stratified`` does).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from tcwsim.report.records import IMP_CAP, PairBoard


@dataclass
class Interval:
    est: float
    lo: float
    hi: float
    n: int

    @property
    def half(self) -> float:
        return (self.hi - self.lo) / 2


def board_bootstrap(values: np.ndarray, rng: np.random.Generator, n_boot: int = 4000
                    ) -> list[Interval]:
    """Means and 95% percentile intervals for one or more columns of board values.

    ``values`` has one row per board and one column per comparison (e.g. each
    candidate against the baseline). All columns are resampled with the same board
    indices, so differences between columns keep their pairing."""
    v = np.asarray(values, dtype=float)
    if v.ndim == 1:
        v = v[:, None]
    n = v.shape[0]
    if n == 0:
        return [Interval(float("nan"), float("nan"), float("nan"), 0) for _ in range(v.shape[1])]
    idx = rng.integers(0, n, size=(n_boot, n))
    boots = v[idx].mean(axis=1)                       # (n_boot, k)
    lo, hi = np.percentile(boots, [2.5, 97.5], axis=0)
    return [Interval(float(v[:, j].mean()), float(lo[j]), float(hi[j]), n)
            for j in range(v.shape[1])]


def per24_interval(values: Sequence[float], k: int, n_natural: int | None,
                   rng: np.random.Generator, n_boot: int = 4000) -> Interval:
    """Net IMPs per 24 natural boards.

    ``values`` are board values on a sample of the occurrences; ``k / n_natural`` is
    the occurrence rate. With ``n_natural=None`` the rate is taken as exact."""
    v = np.asarray(values, dtype=float)
    if n_natural is None:
        rate = float(k)
        rates = np.full(n_boot, rate)
    else:
        rate = k / n_natural
        rates = rng.binomial(n_natural, rate, size=n_boot) / n_natural
    idx = rng.integers(0, len(v), size=(n_boot, len(v)))
    boots = 24 * rates * v[idx].mean(axis=1)
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return Interval(24 * rate * float(v.mean()), float(lo), float(hi), len(v))


@dataclass
class Missing:
    """How unscored boards limit a mean (PRD §9.2)."""
    total: int                 # opportunities
    complete: int              # boards with all four vulnerabilities scored
    complete_mean: float       # mean over complete boards only
    known_contribution: float  # sum over complete boards / total
    lo: float                  # bounds of the mean over all boards
    hi: float


def missing_summary(boards: Sequence[PairBoard], cap: int = IMP_CAP) -> Missing:
    total = len(boards)
    done = [b.d_mean for b in boards if b.complete]
    s = float(sum(done))
    lo = sum(b.bounds(cap)[0] for b in boards) / total if total else float("nan")
    hi = sum(b.bounds(cap)[1] for b in boards) / total if total else float("nan")
    return Missing(total, len(done), s / len(done) if done else float("nan"),
                   s / total if total else float("nan"), lo, hi)


def missing_from_values(known: Sequence[float], unknown: int, cap: int = IMP_CAP) -> Missing:
    """Same as ``missing_summary`` from plain numbers (board values and a count)."""
    total = len(known) + unknown
    s = float(sum(known))
    return Missing(total, len(known), s / len(known) if known else float("nan"),
                   s / total, (s - cap * unknown) / total, (s + cap * unknown) / total)


def sample_size(f: float, sigma: float, half: float, z: float = 1.96) -> int:
    """Boards on which the arms differ needed for a per-24 half width ``half``.

    n = (z * 24 * f * sigma / half)^2, with f the divergence rate per board and
    sigma the standard deviation of the per-board difference (from a pilot)."""
    return int(np.ceil((z * 24 * f * sigma / half) ** 2))
