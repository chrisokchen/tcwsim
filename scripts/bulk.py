"""Bulk verification of the bidding engine (plan M6 ① and the core M7 check).

For strong and weak notrump, ``n`` conditioned deals x every defence:
counts illegal calls, contradictory shown information, boards where a player's
shown information does not contain the real hand, forcing calls passed by partner,
and auctions that did not finish.

    uv run python scripts/bulk.py 10000
"""

import sys
import time
from collections import Counter

from tcwsim.bidding.engine import Board, bid_board, consistency_violations
from tcwsim.deal.dealer import Dealer, balanced, hcp_between
from tcwsim.hand.evaluate import deal_hands
from tcwsim.sanity.checker import check
from tcwsim.systems.defenses import ALL, VARIANTS


def nt_condition(lo: int, hi: int):
    return lambda b: hcp_between(b, "E", lo, hi) & balanced(b, "E")


def main(n: int) -> int:
    t0 = time.time()
    total = illegal = conflicts = boards_bad = forced_pass = unfinished = 0
    kinds: Counter[tuple[str, str, str]] = Counter()
    examples: dict[tuple[str, str, str], tuple[str, str]] = {}
    for weak, (lo, hi) in ((False, (15, 17)), (True, (12, 14))):
        deals = Dealer(seed=1201 + weak).deal(n, nt_condition(lo, hi))
        for d in ALL + VARIANTS:
            for k, pbn in enumerate(deals):
                st = bid_board(Board(deal_hands(pbn), d.code, weak_nt=weak,
                                     ns_vul=k % 2 == 1, ew_vul=k % 4 >= 2))
                total += 1
                illegal += len(st.illegal)
                conflicts += len(st.inconsistent)
                unfinished += st.status != "complete"
                fp = [f for f in check(st) if f.code == "forcing_passed"]
                forced_pass += len(fp)
                for f in fp[:1]:
                    if forced_pass <= 5:
                        print("FORCING-PASSED", d.code, weak, pbn, " ".join(st.auction.calls))
                for x in st.illegal:
                    print("ILLEGAL", d.code, weak, x)
                violations = consistency_violations(st)
                boards_bad += bool(violations)
                for v in violations:
                    seat = v[0]
                    mine = [s for s in st.steps if s.seat == seat]
                    key = (d.code, seat, mine[-1].reason.split("（")[0] if mine else "")
                    kinds[key] += 1
                    examples.setdefault(key, (" ".join(s.call for s in st.steps), v))
    print(f"auctions {total}  illegal {illegal}  narrow-conflicts {conflicts}  "
          f"boards-with-violations {boards_bad}  forcing-passed {forced_pass}  "
          f"unfinished {unfinished}  ({time.time() - t0:.0f}s)")
    for key, c in kinds.most_common(25):
        print(c, key, *examples[key])
    return 1 if illegal or conflicts or boards_bad or forced_pass or unfinished else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main(int(sys.argv[1]) if len(sys.argv) > 1 else 1000))
