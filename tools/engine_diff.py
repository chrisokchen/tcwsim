"""Re-estimate a 1M study's quiet layer with the general engine (plan R2-8, PRD §9.5).

Same boards, two models: the R1 situation engine and the general uninterfered
engine (``run_var(engine="uninterfered")``), both in strict mode, base and every
variant. PRD §9.5 row 3 ("improve the model, measure the effect"): the report lists
the expected changes, every table whose calls differ between the engines with its
first different call and the reason, and the per-24 result of each variant under
both engines with the paired difference.

    python tools/engine_diff.py BASE.bbdsl.yaml VARIANT_DIR POOL.json OUT.md [--sfx=-wide]
        [--limit=N]

VARIANT_DIR holds TCW-1M4M-{B,C,A6,A8}{sfx}.bbdsl.yaml. Paths and output are private.
"""

from __future__ import annotations

import json
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np

from tcwsim.engine.hand import parse_deal
from tcwsim.engine.system import DefinitionBidder
from tcwsim.engine.uninterfered import bid_table
from tcwsim.experiment import run_var as RV
from tcwsim.stats.freq_ci import per24_interval

VARIANTS = ("B", "C", "A6", "A8")
ENGINES = {"situation": "R1 局面引擎", "uninterfered": "通用無干擾引擎"}


def boards_from_pool(pool: dict, base: DefinitionBidder, limit: int | None) -> list[RV.Board]:
    out = []
    for row in pool["rows"][:limit]:
        south = parse_deal(row["pbn"])["S"]
        resp = base.intent(south, [f"1{row['M']}"])
        east = {s: "" if a == "Pass" else a for s, a in row["east"].items()}
        out.append(RV.Board(row["index"], row["pbn"], row["M"], resp, east, row["div"],
                            row["dd"]))
    return out


def _first_diff(a: list[str], b: list[str]) -> int:
    return next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))


def _why(t_old, t_new, pbn: str, ns: DefinitionBidder) -> str:
    """Reason of one engine difference, read from the new engine's table."""
    i = _first_diff(t_old.calls, t_new.calls)
    if t_new.state == "unscorable" and i >= len(t_new.calls) - 1:
        tab = bid_table(parse_deal(pbn), ns, "N", t_new.vul, mode="strict")
        what = ";".join(sorted({s.split(":", 1)[1] for s in tab.skipped})) or t_new.reason
        return f"新引擎不可評：{t_new.reason}（{what}）"
    if t_old.state == "unscorable":
        return f"舊引擎不可評：{t_old.reason}"
    tr = t_new.trace[i] if i < len(t_new.trace) else None
    if tr is not None and tr.layer == "fallback":
        return f"新引擎收尾：{tr.rule_id}"
    if tr is not None and tr.layer == "node":
        return "新引擎套用覆寫（身價／座位）"
    return "其他"


def main(argv: list[str]) -> int:
    opts = dict(a[2:].split("=", 1) for a in argv if a.startswith("--"))
    base_p, vdir, pool_p, out = (a for a in argv if not a.startswith("--"))
    sfx = opts.get("sfx", "")
    limit = int(opts["limit"]) if "limit" in opts else None
    base = DefinitionBidder.load(base_p)
    cands = {v: DefinitionBidder.load(Path(vdir) / f"TCW-1M4M-{v}{sfx}.bbdsl.yaml")
             for v in VARIANTS}
    arms = {"base": base, **cands}
    pool = json.loads(Path(pool_p).read_text(encoding="utf-8"))
    boards = boards_from_pool(pool, base, limit)
    res, secs = {}, {}
    for eng in ENGINES:
        t0 = time.time()
        res[eng] = RV.run(boards, base, cands, layers=["quiet"], styles=[], mode="strict",
                          shortcut="none", n_natural=pool["deals"], engine=eng)
        secs[eng] = time.time() - t0

    # ---- tables: same (arm, board, vul) under the two engines
    def key(t):
        return (t.arm, t.board_id, t.vul)
    old = {key(t): t for t in res["situation"].tables}
    new = {key(t): t for t in res["uninterfered"].tables}
    diffs, why = [], Counter()
    for k, t in old.items():
        u = new[k]
        if t.calls != u.calls or t.state != u.state:
            w = _why(t, u, res["situation"].deals[k[1]], arms[k[0]])
            why[w] += 1
            diffs.append((k, t, u, w))
    n_tables = len(old)
    states = {e: Counter(t.state for t in res[e].tables) for e in ENGINES}

    # ---- per 24: each variant under both engines, and the paired engine difference
    lines = ["# 1M–4M 第一層用通用引擎重估（R2-8）", "",
             f"- 牌池：`{Path(pool_p).name}`，{len(boards):,} 副（自然發牌 {pool['deals']:,} 副）；版本後綴 `{sfx or '（無）'}`",
             f"- 基準：`{Path(base_p).name}`；變體：{'、'.join(VARIANTS)}；兩種引擎都用嚴格模式、不用加速",
             f"- 耗時：舊引擎 {secs['situation']:.0f} 秒，新引擎 {secs['uninterfered']:.0f} 秒",
             "- 判讀依 PRD §9.5 第三列（同一批牌，新舊模型各一版）", "",
             "## 預期變動（跑之前寫下）", "",
             "1. 第一家開叫、東西全 Pass：座位與已 Pass 覆寫不會成立；",
             "2. 身價覆寫會套用：舊引擎不看身價，新引擎依身價各叫一次；",
             "3. 定義檔沒有叫品而本方還欠一叫時，新引擎用共用收尾，舊引擎 Pass（嚴格模式算不可評）；",
             "4. 新引擎多回報「沒執行的覆寫」，嚴格模式算不可評。", "",
             "## 逐桌比較", "",
             f"- 共 {n_tables:,} 桌（基準與四個變體 × 每副 4 個身價）；叫序或狀態不同：**{len(diffs):,}** 桌", "",
             "| 狀態 | " + " | ".join(ENGINES.values()) + " |", "| --- | ---: | ---: |"]
    for s in ("done", "fallback", "unscorable"):
        lines.append(f"| {s} | {states['situation'][s]:,} | {states['uninterfered'][s]:,} |")
    lines += ["", "### 不同的原因", "", "| 原因 | 桌數 |", "| --- | ---: |"]
    lines += [f"| {w} | {n:,} |" for w, n in why.most_common()]
    lines += ["", "## 每 24 副的差（變體 − 基準，IMP）", "",
              "| 變體 | 舊引擎 | 新引擎 | 新 − 舊（同牌配對） | 有差的牌 | 兩邊都可評的牌 |",
              "| --- | --- | --- | --- | ---: | ---: |"]
    rng = np.random.default_rng(0)
    for v in VARIANTS:
        iv = {e: res[e].per24(v, "quiet", RV.ALL) for e in ENGINES}
        po = {p.fingerprint: p for p in res["situation"].pairs if p.cand == v}
        pn = {p.fingerprint: p for p in res["uninterfered"].pairs if p.cand == v}
        both = [f for f in po if po[f].complete and pn[f].complete]
        d = [pn[f].d_mean - po[f].d_mean for f in both]
        changed = sum(1 for x in d if abs(x) > 1e-9)
        O = res["situation"].cells[(v, "quiet", RV.ALL)].O
        dd = per24_interval(d, O, pool["deals"], rng) if d else None

        def fmt(x):
            return "—" if x is None else f"{x.est:+.3f} [{x.lo:+.3f}, {x.hi:+.3f}]"
        lines.append(f"| {v} | {fmt(iv['situation'])} | {fmt(iv['uninterfered'])} | {fmt(dd)} "
                     f"| {changed:,} | {len(both):,} |")
    lines += ["", "## 明細（前 60 桌）", "",
              "| 牌 | 版本 | 身價 | 舊叫序 | 新叫序 | 原因 |", "| --- | --- | --- | --- | --- | --- |"]
    for (arm, bid, vul), t, u, w in diffs[:60]:
        lines.append(f"| {bid} | {arm} | {vul} | {' '.join(t.calls)} | {' '.join(u.calls)} | {w} |")
    Path(out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[:40]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
