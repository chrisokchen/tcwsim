"""Which tables of an old 1M pool would strict mode refuse? (plan R1-5)

Runs every table of a 12/03-style pool (rows with pbn, div, east) in legacy and in
strict mode, checks that the two modes agree wherever strict mode has no objection,
and writes a Markdown list of the refused tables with their reason.

    python tools/strict_diff.py BASE.bbdsl.yaml VARIANT_DIR POOL.json OUT.md [--sfx=-wide]

VARIANT_DIR holds TCW-1M4M-{B,C,A6,A8}{sfx}.bbdsl.yaml. Paths and output are private.
"""

from __future__ import annotations

import json
import sys
import time
from collections import Counter
from pathlib import Path

from tcwsim.engine import situation as S
from tcwsim.engine.hand import VULS, parse_deal
from tcwsim.engine.system import DefinitionBidder
from tcwsim.report import records as R

SETTINGS = [(1, "保守", "")] + [(2, st, v) for st in ("保守", "積極") for v in VULS]


def main(argv: list[str]) -> int:
    opts = [a for a in argv if a.startswith("--")]
    base, vdir, pool, out = (a for a in argv if not a.startswith("--"))
    sfx = next((o.split("=", 1)[1] for o in opts if o.startswith("--sfx=")), "")
    t0 = time.time()
    arms = {"A": DefinitionBidder.load(base)}
    for v in ("B", "C", "A6", "A8"):
        arms[v] = DefinitionBidder.load(Path(vdir) / f"TCW-1M4M-{v}{sfx}.bbdsl.yaml")
    rows = json.loads(Path(pool).read_text(encoding="utf-8"))["rows"]
    seen: dict[tuple, tuple] = {}
    tables = 0
    mismatch: list[str] = []
    for row in rows:
        hands = parse_deal(row["pbn"])
        for arm in ["A"] + row["div"]:
            for layer, style, vul in SETTINGS:
                if layer == 2 and row["east"][style] != "Pass":
                    continue
                key = (row["pbn"], arm, layer, style, vul)
                if key in seen:
                    continue
                leg = S.bid_board(hands, arms[arm], layer, vul or "none", style)
                st = S.bid_board(hands, arms[arm], layer, vul or "none", style, mode="strict")
                tables += 1
                if st.state == R.UNSCORABLE:
                    if not leg.flags or st.reason != leg.flags[0]:
                        mismatch.append(f"{key}: strict {st.reason}, legacy flags {leg.flags}")
                    seen[key] = (st.reason, " ".join(leg.calls), " ".join(st.calls),
                                 st.trace[-1].rule_id)
                elif st.calls != leg.calls or leg.flags:
                    mismatch.append(f"{key}: strict done but legacy differs {leg.flags}")
    refused = {k: v for k, v in seen.items()}
    by = Counter((k[1], v[0]) for k, v in refused.items())
    boards = Counter(v[0] for v in refused.values())
    lines = [
        "# 嚴格模式會拒絕的桌（R1-5 自動產生）", "",
        f"- 牌池：`{Path(pool).name}`，{len(rows):,} 副；版本後綴 `{sfx or '（無）'}`",
        f"- 共跑 {tables:,} 桌（每桌各跑寬鬆、嚴格兩次），{time.time() - t0:.0f} 秒",
        (f"- 嚴格模式拒絕 {len(refused):,} 桌；兩種模式在其餘桌完全相同："
         f"{'是' if not mismatch else '否，見文末'}"), "",
        "## 依原因", "", "| 原因 | 桌數 |", "| --- | ---: |",
        *(f"| {r} | {n:,} |" for r, n in boards.most_common()), "",
        "## 依版本與原因", "", "| 版本 | 原因 | 桌數 |", "| --- | --- | ---: |",
        *(f"| {a} | {r} | {n:,} |" for (a, r), n in sorted(by.items())), "",
        "## 明細（前 200 桌）", "",
        "| 牌 | 版本 | 層 | 風格 | 身價 | 原因 | 寬鬆叫序 | 嚴格停在 | 停在的規則 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for (pbn, arm, layer, style, vul), (reason, lc, sc, rule) in list(refused.items())[:200]:
        lines.append(f"| `{pbn}` | {arm} | L{layer} | {style} | {vul or '-'} | {reason} | "
                     f"{lc} | {sc} | {rule} |")
    if mismatch:
        lines += ["", "## 兩種模式不一致", "", *(f"- {m}" for m in mismatch[:50])]
    Path(out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"tables {tables:,}, refused {len(refused):,}, mismatch {len(mismatch)}, "
          f"{time.time() - t0:.0f}s; {dict(boards)}")
    return 1 if mismatch else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
