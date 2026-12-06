"""Pilot for whole-system comparisons (plan R2-9, PRD VAR-09 and §9.4).

Random deals; board i has dealer NESW[i % 4]. North-South bid each board with
system A and with system B, East-West pass (uninterfered engine, strict mode), at
each of the four vulnerabilities. A board's value is the IMP difference B − A from
North-South's side, averaged over the vulnerabilities (as in the variant studies);
the value at the rotated vulnerability alone (VULS[(i // 4) % 4]) is shown too.

Reported per pair of systems: coverage (both tables scorable), divergence rate f,
standard deviation of the board value over all scorable boards and over the divergent
ones, the per-24 estimate, and the boards needed for a target half-width h per 24:
n = (1.96 × 24 × σ / h)² (σ over all boards, so f is already inside). Also the
bidding speed of each system (ms per table, one table per board).

    python tools/system_pilot.py OUT.md -n N A=PATH B=PATH [C=PATH ...]

Every pair of the named systems is compared. Paths and output are private.
"""

from __future__ import annotations

import argparse
import itertools
import time
from pathlib import Path

import numpy as np

from tcwsim.dd.score import imps
from tcwsim.dd.solver import dd_tables
from tcwsim.deal.dealer import Dealer
from tcwsim.engine.hand import parse_deal
from tcwsim.engine.system import DefinitionBidder
from tcwsim.engine.uninterfered import bid_table
from tcwsim.experiment.scoring import MissingDD, score_contract
from tcwsim.report import records as R

SEED = 20261206
TARGETS = (1.0, 0.5, 0.25)


def bid_all(name: str, b: DefinitionBidder, deals: list[str], dds: list) -> dict:
    """Scores per (board, vul); None where the table is unscorable. Plus timing."""
    out, fallback, unscorable, reasons = {}, 0, 0, {}
    t0 = time.perf_counter()
    for i, pbn in enumerate(deals):
        hands = parse_deal(pbn)
        for v in R.VULS:
            t = bid_table(hands, b, "NESW"[i % 4], v, mode="strict")
            if t.state == R.UNSCORABLE:
                out[(i, v)] = None
                unscorable += 1
                reasons[t.reason] = reasons.get(t.reason, 0) + 1
                continue
            fallback += t.state == R.FALLBACK_DONE
            try:
                out[(i, v)] = (score_contract(t.contract, dds[i], v), tuple(t.calls))
            except MissingDD:
                out[(i, v)] = None
    secs = time.perf_counter() - t0
    return {"name": name, "tables": out, "ms": secs * 1000 / (len(deals) * len(R.VULS)),
            "fallback": fallback, "unscorable": unscorable, "reasons": reasons}


def speed(b: DefinitionBidder, deals: list[str]) -> float:
    """ms per table with an empty cache, one table per board (rotated vulnerability)."""
    b._cache.clear()
    t0 = time.perf_counter()
    for i, pbn in enumerate(deals):
        bid_table(parse_deal(pbn), b, "NESW"[i % 4], R.VULS[(i // 4) % 4], mode="strict")
    return (time.perf_counter() - t0) * 1000 / len(deals)


def compare(a: dict, b: dict, n: int, rng) -> dict:
    vals, rot, dvals = [], [], []
    for i in range(n):
        cells = [(a["tables"][(i, v)], b["tables"][(i, v)]) for v in R.VULS]
        if any(x is None or y is None for x, y in cells):
            continue
        d = [imps(y[0] - x[0]) for x, y in cells]
        vals.append(float(np.mean(d)))
        rv = R.VULS.index(R.VULS[(i // 4) % 4])
        rot.append(float(d[rv]))
        if any(x[1] != y[1] for x, y in cells):
            dvals.append(vals[-1])
    v = np.array(vals)
    boot = [rng.choice(v, len(v)).mean() * 24 for _ in range(2000)] if len(v) else [0]
    sd = float(v.std(ddof=1)) if len(v) > 1 else float("nan")
    return {"n": len(v), "f": len(dvals) / len(v) if len(v) else 0.0, "sd": sd,
            "sd_div": float(np.std(dvals, ddof=1)) if len(dvals) > 1 else float("nan"),
            "sd_rot": float(np.std(rot, ddof=1)) if len(rot) > 1 else float("nan"),
            "per24": float(v.mean() * 24) if len(v) else 0.0,
            "lo": float(np.percentile(boot, 2.5)), "hi": float(np.percentile(boot, 97.5)),
            "need": {h: int(np.ceil((1.96 * 24 * sd / h) ** 2)) for h in TARGETS}}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("-n", type=int, default=2000)
    ap.add_argument("systems", nargs="+", help="NAME=PATH")
    args = ap.parse_args(argv)
    systems = dict(s.split("=", 1) for s in args.systems)
    deals = Dealer(SEED).deal(args.n)
    t0 = time.perf_counter()
    dds = dd_tables(deals)
    dd_ms = (time.perf_counter() - t0) * 1000 / len(deals)
    bidders = {k: DefinitionBidder.load(Path(p)) for k, p in systems.items()}
    fast = {k: speed(b, deals) for k, b in bidders.items()}
    runs = {k: bid_all(k, b, deals, dds) for k, b in bidders.items()}
    rng = np.random.default_rng(0)
    L = ["# 整套制度比較的試跑（R2-9）", "",
         f"- 牌：{args.n:,} 副隨機牌（種子 {SEED}），發牌者輪替；每副四個身價各叫一次，東西全 Pass；嚴格模式",
         "- 每副的值 = 四個身價 IMP（B − A，南北方向）的平均；另列只用輪替身價那一桌的標準差",
         f"- 雙明手：{dd_ms:.1f} 毫秒／副", "",
         "## 制度", "", "| 制度 | 檔案 | 叫牌速度（毫秒／桌，空快取） | 不可評的桌 | 用到收尾的桌 |",
         "| --- | --- | ---: | ---: | ---: |"]
    for k, p in systems.items():
        r = runs[k]
        tot = args.n * len(R.VULS)
        L.append(f"| {k} | `{Path(p).name}` | {fast[k]:.2f} | {r['unscorable']:,}（{r['unscorable'] / tot:.1%}） "
                 f"| {r['fallback']:,}（{r['fallback'] / tot:.1%}） |")
    L += ["", "## 每副差（B − A）", "",
          "| A | B | 兩邊都可評 | 叫序不同的牌 f | σ（全部） | σ（只算叫序不同的牌） | σ（單一身價） | 每 24 副（95%） | "
          + " | ".join(f"h = ±{h}" for h in TARGETS) + " |",
          "| --- | --- | ---: | ---: | ---: | ---: | ---: | --- | " + " | ".join("---:" for _ in TARGETS) + " |"]
    for a, b in itertools.combinations(systems, 2):
        c = compare(runs[a], runs[b], args.n, rng)
        L.append(f"| {a} | {b} | {c['n']:,}（{c['n'] / args.n:.1%}） | {c['f']:.1%} | {c['sd']:.2f} | "
                 f"{c['sd_div']:.2f} | {c['sd_rot']:.2f} | {c['per24']:+.2f} [{c['lo']:+.2f}, {c['hi']:+.2f}] | "
                 + " | ".join(f"{c['need'][h]:,}" for h in TARGETS) + " |")
    L += ["", "h 是每 24 副的目標半寬（IMP）；表中是需要的副數 n =（1.96 × 24 × σ ÷ h）²。", "",
          "## 不可評的原因", "", "| 制度 | 原因 | 桌數 |", "| --- | --- | ---: |"]
    for k, r in runs.items():
        L += [f"| {k} | {why} | {n:,} |" for why, n in sorted(r["reasons"].items(), key=lambda x: -x[1])]
    Path(args.out).write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
