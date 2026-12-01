"""Pre-compute deal sets (with DD tables) for East opening 1NT after 1-3 passes.

    uv run python scripts/build_strata.py --n 10000
"""

from __future__ import annotations

import argparse
import time

from tcwsim.match.runner import load_deals


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=10000)
    ap.add_argument("--seed", type=int, default=20261130)
    a = ap.parse_args()
    for weak in (False, True):
        for prior in (1, 2, 3):
            t0 = time.time()
            ds = load_deals(a.n, weak, a.seed + (1 if weak else 0), prior)
            print(f"weak={weak} prior={prior} n={len(ds.deals)} {time.time() - t0:.0f}s",
                  flush=True)


if __name__ == "__main__":
    main()
