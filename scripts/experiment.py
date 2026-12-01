"""Run a paired round-robin experiment and write a Markdown report.

    uv run python scripts/experiment.py E1 --n 20000 --strata 10000   # GBB replication
    uv run python scripts/experiment.py E2 --n 20000 --strata 10000   # + TCW, strong NT
    uv run python scripts/experiment.py E3 --n 20000 --strata 10000 --weak

``--strata N`` adds deal sets where East opens 1NT after 1, 2 and 3 passes (N deals
each, see ``scripts/build_strata.py``) and weights the four strata by how often each
occurs (audit 2026-11-29 §6). Without it, the per-24 figure assumes the result on
"East deals and opens" holds in every position (the earlier, cruder conversion).
"""

from __future__ import annotations

import argparse
import itertools
import sys
import time
from pathlib import Path

import numpy as np

from tcwsim.match.runner import load_deals, play
from tcwsim.stats.paired import Stratified, imp_array, nt_opening_strata, stratified

GBB = ["NAT", "AST", "BRZ", "CAP", "DONT", "LDY", "MLD", "RIP", "SUC"]
TCW = ["TCW-A", "TCW-B"]
# Larsson (2021) pp.105-110: 5533 + defence minus 5533 natural, IMPs per 24 boards.
# These are differences of two teams' averages in a four-team round robin, not a
# head-to-head result, so they are shown for direction only (audit §6).
GBB_VS_NAT = {"AST": -0.37, "BRZ": 0.37, "CAP": 0.34, "DONT": 0.55, "LDY": 0.37,
              "MLD": 0.17, "RIP": 0.19, "SUC": -0.48}
NAMES = {"NAT": "自然", "AST": "Astro", "BRZ": "Brozel", "CAP": "Cappelletti", "DONT": "DONT",
         "LDY": "Landy", "MLD": "Multi-Landy", "RIP": "Ripcord", "SUC": "Suction",
         "TCW-A": "台中王制 v1.1", "TCW-B": "台中王制 v1.1 + A15",
         "TCW-C": "台中王制：3♣／3♦ 要 7 張", "TCW-S1": "台中王制：X 罰倍、♠ 改叫 2♠",
         "TCW-CS1": "台中王制：TCW-C 加 TCW-S1", "TCW-12": "台中王制 v1.2"}
FLAGS = [("too_low", "過低"), ("too_high", "過高"), ("short_trump", "王牌太短"),
         ("nt_with_fit", "有配合打 NT"), ("not_longest", "非最長配合"),
         ("shown_info", "資訊不符"), ("inconsistent", "資訊矛盾"),
         ("forcing_passed", "迫叫被 P"), ("illegal", "非法")]
POS = ["東家第一家", "一家 P 後", "兩家 P 後", "三家 P 後"]


def run(name: str, codes: list[str], n: int, weak: bool, seed: int, n_strata: int) -> str:
    t0 = time.time()
    lo, hi = (12, 14) if weak else (15, 17)
    priors = [0, 1, 2, 3] if n_strata else [0]
    sets = [load_deals(n if k == 0 else n_strata, weak, seed, k) for k in priors]
    t_dd = time.time() - t0
    results = {c: [play(ds, c) for ds in sets] for c in codes}
    t_bid = time.time() - t0 - t_dd
    strata = nt_opening_strata(lo, hi)
    weights = strata if n_strata else [sum(strata)]
    rng = np.random.default_rng(seed)
    pair: dict[tuple[str, str], Stratified] = {}
    differ: dict[tuple[str, str], float] = {}
    for a, b in itertools.combinations(codes, 2):
        diffs = [imp_array(ra.ns_score - rb.ns_score).astype(float)
                 for ra, rb in zip(results[a], results[b])]
        r = stratified(diffs, weights, rng)
        pair[(a, b)] = r
        pair[(b, a)] = Stratified(-r.per24, -r.hi, -r.lo, [-x for x in r.strata])
        sa, sb = results[a][0].ns_score, results[b][0].ns_score
        differ[(a, b)] = differ[(b, a)] = float((sa != sb).mean())

    nt_label = "弱 NT 12–14" if weak else "強 NT 15–17"
    out = [f"# {name}｜{nt_label}", "",
           f"- 牌：東家開 1NT 的條件發牌，種子 {seed}；雙明手計分，身價四種輪替"]
    for k, ds in zip(priors, sets):
        out.append(f"  - {POS[k]}：{len(ds.deals):,} 副，佔所有牌 {strata[k]:.2%}")
    if n_strata:
        out.append(f"- 換算：每 24 副 IMP = 24 × Σ（各層每副 IMP × 該層佔所有牌比例），"
                   f"四層合計 {sum(strata):.2%}；區間同時重抽各層牌與層權重")
    else:
        out.append(f"- 換算（舊口徑）：只用東家第一家開叫的牌，乘以任一位置 1NT 開叫率 "
                   f"{sum(strata):.2%}；假設各位置的差異相同")
    out += [("- 開叫模型：12 點以上、20 法則、或 6 張以上套且 5 點以上即開叫；"
            "先開叫者為平均牌且點力在範圍內就開 1NT"),
            f"- 耗時：雙明手 {t_dd:.0f} 秒（有快取則近 0），叫牌與計分 {t_bid:.0f} 秒", ""]

    rows = []
    for a in codes:
        rows.append((float(np.mean([pair[(a, b)].per24 for b in codes if b != a])), a))
    rows.sort(reverse=True)
    out += ["## 1. 循環賽總表（對其他所有方案的平均，每 24 副 IMP）", "",
            "| 名次 | 方案 | 每 24 副 IMP | 進場率（東家第一家） |", "| --- | --- | --- | --- |"]
    for k, (v, a) in enumerate(rows, 1):
        out.append(f"| {k} | {NAMES[a]}（{a}） | **{v:+.2f}** | {results[a][0].entered.mean():.1%} |")

    if "NAT" in codes:
        head = "| 方案 | 每 24 副 | 95% 信賴區間 | " + " | ".join(
            f"{POS[k]}（每副）" for k in priors) + " | 兩室不同 |"
        if not weak:
            head = head[:-1] + "| GBB 四隊榜（口徑不同） |"
        out += ["", "## 2. 與自然防禦（X 罰倍）直接比較", "", head,
                "| " + " | ".join("---" for _ in head.split("|")[1:-1]) + " |"]
        for a in codes:
            if a == "NAT":
                continue
            r = pair[(a, "NAT")]
            cells = [f"{NAMES[a]}（{a}）", f"**{r.per24:+.2f}**", f"{r.lo:+.2f}～{r.hi:+.2f}"]
            cells += [f"{x:+.3f}" for x in r.strata] + [f"{differ[(a, 'NAT')]:.1%}"]
            if not weak:
                g = GBB_VS_NAT.get(a)
                cells.append(f"{g:+.2f}" if g is not None else "—")
            out.append("| " + " | ".join(cells) + " |")
        if not weak:
            out += ["", ("GBB 欄是書中四隊循環賽兩隊平均之差，與本表的直接交手不是同一個量，"
                    "只看方向，不計算差距。")]

    out += ["", "## 3. 兩兩對戰矩陣（列對行，每 24 副 IMP）", "",
            "| | " + " | ".join(codes) + " |", "| --- | " + " | ".join("---" for _ in codes) + " |"]
    for a in codes:
        cells = ["—" if a == b else f"{pair[(a, b)].per24:+.2f}" for b in codes]
        out.append(f"| {a} | " + " | ".join(cells) + " |")

    n0 = len(sets[0].deals)
    out += ["", "## 4. 合理性檢查器標記（東家第一家，每千副）", "",
            "| 方案 | " + " | ".join(t for _, t in FLAGS) + " |",
            "| --- | " + " | ".join("---" for _ in FLAGS) + " |"]
    for a in codes:
        f = results[a][0].flags
        out.append(f"| {a} | " + " | ".join(f"{f.get(k, 0) * 1000 / n0:.1f}" for k, _ in FLAGS)
                   + " |")

    out += ["", "## 5. 南北的行動時機（東家第一家）", "",
            "| 方案 | 制度進場（直接或平衡位置） | 南北任何非 P 叫品 | 其中未經制度進場、由自然叫牌器延後介入 |",
            "| --- | --- | --- | --- |"]
    for a in codes:
        r = results[a][0]
        any_ns = np.array([bool(x) for x in r.first_ns])
        late = any_ns & ~r.entered
        out.append(f"| {a} | {r.entered.mean():.1%} | {any_ns.mean():.1%} | {late.mean():.1%} |")

    if name == "E1":
        out += ["", "## 6. 重現閘門（計畫 §5.3，依稽核意見修訂）", ""] + gate(pair)
    return "\n".join(out) + "\n"


def gate(pair) -> list[str]:
    vs = {a: pair[(a, "NAT")].per24 for a in GBB if a != "NAT"}
    vs["NAT"] = 0.0
    order = sorted(vs, key=vs.get)
    big3 = [vs["LDY"], vs["BRZ"], vs["CAP"]]
    same_dir = [a for a, g in GBB_VS_NAT.items() if np.sign(vs[a]) == np.sign(g)]
    checks = [
        ("Suction 在最後兩名", "SUC" in order[:2]),
        ("Landy、Brozel、Cappelletti 彼此差距 < 0.3", max(big3) - min(big3) < 0.3),
        ("DONT 對自然為正", vs["DONT"] > 0),
    ]
    lines = ["| 檢查 | 結果 |", "| --- | --- |"]
    lines += [f"| {c} | {'通過' if ok else '**未通過**'} |" for c, ok in checks]
    lines += ["", (f"- 參考（不列入放行）：相對自然的方向與 GBB 一致 {len(same_dir)}／8 種。"
              "GBB 的數字是四隊榜的平均差，不是直接交手，方向只供對照。"),
              f"- 閘門判定：**{'通過' if all(ok for _, ok in checks) else '未通過'}**"]
    return lines


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    ap.add_argument("--n", type=int, default=2000)
    ap.add_argument("--strata", type=int, default=0, help="deals per stratum 1-3 (0 = off)")
    ap.add_argument("--weak", action="store_true")
    ap.add_argument("--seed", type=int, default=20261130)
    ap.add_argument("--out", type=Path, default=Path("runs/reports"))
    ap.add_argument("--codes", help="comma-separated method codes (default by experiment)")
    ap.add_argument("--tag", default="", help="suffix for the report file name")
    a = ap.parse_args()
    codes = a.codes.split(",") if a.codes else (GBB if a.name == "E1" else GBB + TCW)
    seed = a.seed + (1 if a.weak else 0)
    report = run(a.name, codes, a.n, a.weak, seed, a.strata)
    a.out.mkdir(parents=True, exist_ok=True)
    strata = f"-s{a.strata}" if a.strata else ""
    path = a.out / f"{a.name}{'-weak' if a.weak else ''}-{a.n}{strata}-seed{seed}{a.tag}.md"
    path.write_text(report, encoding="utf-8")
    print(report)
    print("written", path)


if __name__ == "__main__":
    main()
