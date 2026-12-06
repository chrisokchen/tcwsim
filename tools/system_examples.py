"""R2-7: replay the worked examples of a system text as gold auctions.

    .venv/Scripts/python tools/system_examples.py <text.md> <definition.yaml> [--out report.md]

Uncontested examples (East-West pass throughout) are bid with the uninterfered
engine in strict mode, with each example's dealer and vulnerability, and
compared call by call (alternatives such as 甲：3♥／乙：4♥ all count). Contested
examples are listed, not replayed: they need the competitive engine (R4).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from tcwsim.audit import examples as E
from tcwsim.engine.system import DefinitionBidder


def report(text_path: str, def_path: str) -> tuple[str, int, int]:
    exs = E.parse(Path(text_path).read_text(encoding="utf-8"))
    bidder = DefinitionBidder.load(def_path)
    un = [e for e in exs if not e.contested]
    rows, ok = [], 0
    for e in un:
        r = E.replay(e, bidder)
        ok += r.match
        if r.match:
            continue
        i = r.first_diff
        x = r.table.trace[i] if i is not None and i < len(r.table.trace) else None
        want = " ".join("/".join(c) for c in e.calls)
        where = f"第 {i + 1} 叫（{x.seat}）`{x.rule_id}`" if x else f"第 {i + 1} 叫"
        rows.append(f"| {e.num} | {e.title} | {want} | {' '.join(r.table.calls)} | {where} | "
                    f"{r.table.state}{(' ' + r.table.reason) if r.table.reason else ''} |")
    out = [f"# 制度牌例逐叫比對：{Path(def_path).name}", "",
           (f"- 牌例 {len(exs)} 個；無干擾 {len(un)} 個（競叫 {len(exs) - len(un)} 個不重演："
            f"{'、'.join(e.num for e in exs if e.contested)}）"),
           f"- 逐叫相同：**{ok} / {len(un)}**（嚴格模式，照各例的發牌者與身價）", ""]
    if rows:
        out += ["## 不同的牌例", "", "| 例 | 題目 | 條文 | 引擎 | 第一個不同 | 狀態 |",
                "| --- | --- | --- | --- | --- | --- |", *rows]
    return "\n".join(out) + "\n", ok, len(un)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("text")
    p.add_argument("definition")
    p.add_argument("--out")
    a = p.parse_args(argv)
    text, _, _ = report(a.text, a.definition)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
