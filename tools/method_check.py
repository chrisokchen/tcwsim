"""Periodic method check: coverage of the board-bootstrap interval (plan R1-2, §9).

Not part of the daily tests. A daily test with a fixed seed is reproducible but
proves nothing about the method (an easy seed passes anyway), and a band such as
93-97% out of 500 runs fails about 3% of the time even when the method is right.

Design, fixed before running:
  - population: IMP-like board values (a discrete mix that is skewed and heavy
    tailed, like real paired differences), true mean known exactly;
  - R repetitions of n boards each, bootstrap 95% interval each time;
  - accept when the count of intervals covering the true mean lies inside the
    central (1 - alpha) binomial band for p = 0.95; alpha = 1% by default.

Usage: python tools/method_check.py [--reps 1000] [--n 400] [--seed 20261207]
"""

from __future__ import annotations

import argparse
import sys
from math import comb
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tcwsim.stats.freq_ci import board_bootstrap

VALUES = np.array([-12, -6, -3, -1, 0, 0, 0, 1, 3, 6, 10, 13], dtype=float)
PROBS = np.array([0.02, 0.05, 0.08, 0.10, 0.20, 0.15, 0.10, 0.10, 0.09, 0.06, 0.04, 0.01])


def band(reps: int, p: float, alpha: float) -> tuple[int, int]:
    pmf = [comb(reps, k) * p**k * (1 - p) ** (reps - k) for k in range(reps + 1)]
    cdf, lo, hi = 0.0, 0, reps
    for k, x in enumerate(pmf):
        cdf += x
        if cdf < alpha / 2:
            lo = k + 1
        if cdf >= 1 - alpha / 2:
            hi = k
            break
    return lo, hi


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=1000)
    ap.add_argument("--n", type=int, default=400)
    ap.add_argument("--boot", type=int, default=2000)
    ap.add_argument("--alpha", type=float, default=0.01)
    ap.add_argument("--seed", type=int, default=20261207)
    a = ap.parse_args(argv)
    probs = PROBS / PROBS.sum()
    truth = float((VALUES * probs).sum())
    rng = np.random.default_rng(a.seed)
    hit = 0
    for _ in range(a.reps):
        x = rng.choice(VALUES, size=a.n, p=probs)
        iv = board_bootstrap(x, rng, a.boot)[0]
        hit += iv.lo <= truth <= iv.hi
    lo, hi = band(a.reps, 0.95, a.alpha)
    ok = lo <= hit <= hi
    print(f"true mean {truth:+.4f}; {hit}/{a.reps} intervals cover it ({hit / a.reps:.1%}); "
          f"accept band {lo}-{hi} (alpha {a.alpha}); {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
