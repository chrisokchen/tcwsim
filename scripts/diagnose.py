"""Where does method A gain or lose against method B? (uses cached deals)

    uv run python scripts/diagnose.py BRZ NAT --n 20000
"""

import argparse
import sys

from tcwsim.hand.evaluate import deal_hands
from tcwsim.match.runner import load_deals, play
from tcwsim.stats.attribution import by_divergence, by_entry_pair
from tcwsim.stats.paired import imp_array


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("a")
    ap.add_argument("b")
    ap.add_argument("--n", type=int, default=20000)
    ap.add_argument("--weak", action="store_true")
    ap.add_argument("--seed", type=int, default=20261130)
    ap.add_argument("--top", type=int, default=8)
    args = ap.parse_args()
    ds = load_deals(args.n, args.weak, args.seed + (1 if args.weak else 0))
    a, b = play(ds, args.a), play(ds, args.b)
    d = imp_array(a.ns_score - b.ns_score)
    print(f"{args.a} vs {args.b}: {d.mean():+.4f} IMP/deal over {len(d)} deals")
    for title, rows in (("進場叫品組合", by_entry_pair(a, b, args.top)),
                        ("首次分歧的叫品", by_divergence(a, b, args.top))):
        print()
        print(f"== {title}（機會數、擺盪數、總 IMP、每次機會、每次擺盪）==")
        for g in rows:
            print(f"{' | '.join(g.key)}  n={g.chances} swings={g.swings} total={g.total:+d} "
                  f"per-chance={g.per_chance:+.3f} per-swing={g.per_swing:+.2f}")
            k = g.worst if g.total < 0 else g.best
            h = deal_hands(ds.deals[k])
            print("      ex S", "/".join(h['S'].suits[s] for s in 'SHDC'), h['S'].hcp,
                  "N", "/".join(h['N'].suits[s] for s in 'SHDC'), h['N'].hcp,
                  "W", "/".join(h['W'].suits[s] for s in 'SHDC'), h['W'].hcp)
            print(f"      {args.a}: {a.auctions[k]} -> {a.contracts[k]} ({a.ns_score[k]:+d})")
            print(f"      {args.b}: {b.auctions[k]} -> {b.contracts[k]} ({b.ns_score[k]:+d})")

if __name__ == "__main__":
    main()
