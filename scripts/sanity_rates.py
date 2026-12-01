"""Sanity-checker flag rates per defence (plan M7).

    uv run python scripts/sanity_rates.py 5000
"""

import sys
from collections import Counter

from tcwsim.bidding.engine import Board, bid_board
from tcwsim.deal.dealer import Dealer, balanced, hcp_between
from tcwsim.hand.evaluate import deal_hands
from tcwsim.sanity.checker import check
from tcwsim.systems.defenses import ALL

CODES = ["too_low", "too_high", "short_trump", "nt_with_fit", "not_longest", "shown_info",
         "illegal"]


def rates(n: int, weak: bool, seed: int = 77) -> dict[str, Counter]:
    lo, hi = (12, 14) if weak else (15, 17)
    deals = Dealer(seed=seed).deal(n, lambda b: hcp_between(b, "E", lo, hi) & balanced(b, "E"))
    out = {}
    for d in ALL:
        c: Counter = Counter()
        for k, pbn in enumerate(deals):
            st = bid_board(Board(deal_hands(pbn), d.code, weak_nt=weak, ns_vul=k % 2 == 1,
                                 ew_vul=k % 4 >= 2))
            for f in check(st):
                c[f.code] += 1
        out[d.code] = c
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
    for weak in (False, True):
        print("weak NT" if weak else "strong NT", f"(per 1000 boards, n={n})")
        print("code   " + " ".join(f"{c:>11}" for c in CODES))
        for code, c in rates(n, weak).items():
            print(f"{code:6} " + " ".join(f"{1000 * c[x] / n:11.1f}" for x in CODES))
