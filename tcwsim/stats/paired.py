"""Paired statistics (plan M10): IMP differences, bootstrap intervals, per-24 scaling."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from tcwsim.dd.score import IMP_LIMITS

_LIMITS = np.array(IMP_LIMITS)


def imp_array(diff: np.ndarray) -> np.ndarray:
    """Vectorised WBF IMP conversion."""
    mags = np.searchsorted(_LIMITS, np.abs(diff), side="right")
    return np.sign(diff) * mags


@dataclass
class Paired:
    mean: float  # IMPs per conditioned deal, A over B
    lo: float  # 95% bootstrap interval
    hi: float
    n: int
    differ: float  # share of deals where the two rooms' NS scores differ


def paired(score_a: np.ndarray, score_b: np.ndarray, rng: np.random.Generator,
           n_boot: int = 2000) -> Paired:
    d = imp_array(score_a - score_b).astype(float)
    n = len(d)
    idx = rng.integers(0, n, size=(n_boot, n))
    boots = d[idx].mean(axis=1)
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return Paired(float(d.mean()), float(lo), float(hi), n, float((score_a != score_b).mean()))


def per24(x: float, p_board: float) -> float:
    """IMPs per conditioned deal -> IMPs per 24-board match.

    ``p_board`` is the share of all boards on which the auction starts with a 1NT
    opening of the kind studied (estimated by ``nt_opening_rate``)."""
    return x * p_board * 24


def nt_opening_strata(lo: int, hi: int, n: int = 400_000, seed: int = 9) -> list[float]:
    """Share of random boards whose first opening is a balanced lo-hi 1NT, split by
    the number of passes before it (0-3). Their sum is ``nt_opening_rate``.

    Opening model: ``tcwsim.deal.dealer.would_open``; the first player who opens
    opens 1NT if balanced and in range."""
    from tcwsim.deal.dealer import Dealer, opens_nt, would_open

    dealer = Dealer(seed=seed)
    hits = np.zeros(4, dtype=np.int64)
    total = 0
    for b in dealer.batches(n):
        size = len(b)
        dealer_seat = np.arange(size) % 4  # rotate dealer over the batch
        opened = np.zeros(size, dtype=bool)
        for step in range(4):
            seat = (dealer_seat + step) % 4
            first = would_open(b, seat) & ~opened
            hits[step] += int((first & opens_nt(b, seat, lo, hi)).sum())
            opened |= first
        total += size
    return [float(h / total) for h in hits]


def nt_opening_rate(lo: int, hi: int, n: int = 400_000, seed: int = 9) -> float:
    """Share of random boards whose first opening is a balanced lo-hi 1NT."""
    return float(sum(nt_opening_strata(lo, hi, n, seed)))


@dataclass
class Stratified:
    per24: float  # IMPs per 24 boards, A over B, all four opening positions
    lo: float
    hi: float
    strata: list[float]  # IMPs per conditioned deal in each stratum


def stratified(diffs: list[np.ndarray], weights: list[float], rng: np.random.Generator,
               n_boot: int = 2000, n_rate: int = 400_000) -> Stratified:
    """Combine per-stratum paired IMP differences into IMPs per 24 boards.

    ``diffs[k]`` are IMPs (A over B) on deals where East opens 1NT after k passes;
    ``weights[k]`` is the share of all boards in that stratum. The interval resamples
    the deals inside each stratum and the weights themselves (multinomial with the
    sample size of the rate estimate)."""
    w = np.asarray(weights)
    means = np.array([d.mean() for d in diffs])
    boot = np.zeros(n_boot)
    probs = np.append(w, 1 - w.sum())
    wb = rng.multinomial(n_rate, probs, size=n_boot)[:, :len(w)] / n_rate
    for k, d in enumerate(diffs):
        idx = rng.integers(0, len(d), size=(n_boot, len(d)))
        boot += wb[:, k] * d[idx].mean(axis=1)
    lo, hi = np.percentile(boot * 24, [2.5, 97.5])
    return Stratified(float((w * means).sum() * 24), float(lo), float(hi),
                      [float(m) for m in means])
