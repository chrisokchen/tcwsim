"""R2-6: the uninterfered engine against bbDsl's own simulator, call by call.

    .venv/Scripts/python tools/compare_bbdsl.py <definition.yaml> -n 10000 [--out report.md]

Deals come from bbDsl's generator (seed 20261206 + i); dealer and vulnerability
rotate. A board is "supported" when the engine used no fallback bid and bbDsl
reported nothing it could not run; on those boards the two auctions must be
identical. The report also gives the fallback rate (PRD: stop above 30%), what
bbDsl could not run, and speed.
"""

from __future__ import annotations

import argparse
import sys
import time
from collections import Counter
from pathlib import Path

from bbdsl.core import sim_engine as se

from tcwsim.engine.hand import Hand
from tcwsim.engine.system import DefinitionBidder
from tcwsim.engine.uninterfered import bid_table
from tcwsim.report import records as R

SEED = 20261206


def hands_of(d) -> dict[str, Hand]:
    def h(bh):
        return Hand({"S": "".join(bh.spades), "H": "".join(bh.hearts),
                     "D": "".join(bh.diamonds), "C": "".join(bh.clubs)})
    return {"N": h(d.north), "E": h(d.east), "S": h(d.south), "W": h(d.west)}


def run(path: str, n: int) -> dict:
    b = DefinitionBidder.load(path, cache=False)
    c: Counter = Counter()
    skip: Counter = Counter()
    seat_unsc: Counter = Counter()
    diffs: list[tuple] = []
    t_eng = t_bb = 0.0
    for i in range(n):
        dealer, vul = "NESW"[i % 4], R.VULS[(i // 4) % 4]
        d = se.generate_deal(seed=SEED + i)
        h = hands_of(d)
        t0 = time.perf_counter()
        t = bid_table(h, b, dealer, vul, mode="legacy")
        t_eng += time.perf_counter() - t0
        t0 = time.perf_counter()
        r = se.simulate_deal(b.doc, deal=d, dealer=dealer, vulnerability=vul,
                             apply_contexts=True)
        t_bb += time.perf_counter() - t0
        theirs = ["P" if s.bid == "Pass" else s.bid.replace("NT", "N") for s in r.auction]
        c["boards"] += 1
        c["side_calls"] += t.side_calls
        c["side_bids"] += sum(1 for x in t.trace if x.layer != "opponent" and x.call != "P")
        c["fallback_bids"] += t.fallback_bids
        c["fallback_passes"] += t.fallback_passes
        c["boards_fallback"] += t.fallback_bids > 0
        c["boards_skipped"] += bool(t.skipped)
        if t.contract is None and not t.skipped:
            c["passed_out"] += 1
        if t.skipped:
            seat_unsc[t.opening_seat or 0] += 1
            for k in set(t.skipped):
                skip[k] += 1
        if not t.skipped and not t.fallback_bids:
            c["supported"] += 1
            if theirs == t.calls:
                c["identical"] += 1
            elif len(diffs) < 10:
                diffs.append((i, dealer, vul, " ".join(t.calls), " ".join(theirs)))
    return {"path": path, "n": n, "c": c, "skip": skip, "seat_unsc": seat_unsc,
            "diffs": diffs, "ms_engine": 1000 * t_eng / n, "ms_bbdsl": 1000 * t_bb / n}


def pct(a: int, b: int) -> str:
    return f"{100 * a / b:.1f}%" if b else "—"


def report(res: dict) -> str:
    c = res["c"]
    n = res["n"]
    out = [f"# 和 bbDsl 逐叫比對：{Path(res['path']).name}", "",
           f"- 副數 {n:,}（種子 {SEED} 起；發牌者、身價輪替）",
           (f"- 可比對的牌（沒用收尾叫品、bbDsl 沒有略過條件）：{c['supported']:,}"
            f"（{pct(c['supported'], n)}）"),
           f"- 其中逐叫相同：**{c['identical']:,}**；不同：{c['supported'] - c['identical']:,}",
           (f"- 收尾叫品：{c['fallback_bids']:,} 個，佔本方非 Pass 叫品 "
            f"{pct(c['fallback_bids'], c['side_bids'])}；用到收尾的牌 "
            f"{pct(c['boards_fallback'], n)}（PRD 停損：三成）"),
           f"- 定義檔沒有叫品而 Pass（不在迫叫中）：{c['fallback_passes']:,} 次",
           (f"- 有 bbDsl 無法執行的條件或覆寫的牌：{c['boards_skipped']:,}"
            f"（{pct(c['boards_skipped'], n)}）"),
           f"- 速度：引擎 {res['ms_engine']:.2f} 毫秒／副；bbDsl 模擬器 {res['ms_bbdsl']:.2f}",
           "", "## 無法執行的條件或覆寫（依開叫座位）", "",
           "| 開叫座位 | 牌數 |", "| --- | ---: |"]
    for s in sorted(res["seat_unsc"]):
        out.append(f"| {s or '無人開叫'} | {res['seat_unsc'][s]:,} |")
    out += ["", "## 最常見的項目（前 15）", "", "| 叫序位置：項目 | 牌數 |", "| --- | ---: |"]
    for k, v in res["skip"].most_common(15):
        out.append(f"| `{k}` | {v:,} |")
    if res["diffs"]:
        out += ["", "## 不同的牌（前 10）", "", "| # | 發牌 | 身價 | 引擎 | bbDsl |",
                "| --- | --- | --- | --- | --- |"]
        out += [f"| {i} | {d} | {v} | {a} | {b} |" for i, d, v, a, b in res["diffs"]]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("definition")
    p.add_argument("-n", type=int, default=10_000)
    p.add_argument("--out")
    a = p.parse_args(argv)
    res = run(a.definition, a.n)
    text = report(res)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    sys.stdout.write(text)
    c = res["c"]
    return 0 if c["identical"] == c["supported"] else 1


if __name__ == "__main__":
    sys.exit(main())
