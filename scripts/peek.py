"""Print a few auctions of one defence with the reason for every call.

    uv run python scripts/peek.py TCW-A 8 [seed]
"""

import sys

from tcwsim.bidding.engine import Board, bid_board
from tcwsim.deal.dealer import Dealer, balanced, hcp_between
from tcwsim.hand.evaluate import deal_hands


def short(h) -> str:
    return "/".join(h.suits[s] for s in "SHDC") + f" {h.hcp}"


def main(code: str, n: int, seed: int) -> None:
    deals = Dealer(seed=seed).deal(
        n * 6, lambda b: hcp_between(b, "E", 15, 17) & balanced(b, "E"))
    shown = 0
    for pbn in deals:
        hands = deal_hands(pbn)
        st = bid_board(Board(hands, code))
        if st.entry is None:
            continue
        shown += 1
        print("S:", short(hands["S"]), "| N:", short(hands["N"]), "| W:", short(hands["W"]))
        print("   ", " ".join(f"{s.seat}:{s.call}" for s in st.steps), "=>",
              st.auction.contract())
        for s in st.steps[1:]:
            print("      ", s.seat, s.call, s.by, s.reason)
        if shown >= n:
            break


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]) if len(sys.argv) > 3 else 5)
