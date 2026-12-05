"""Compare the health check of two definitions on the same deals (plan R1-4, AUD-06).

``tcwsim audit-diff OLD NEW`` deals the same seeds for both versions and lists:
  - problems that went away and problems that are new;
  - deals whose auction changed, and among them the deals that were clean in OLD
    (passed every check) but now bid differently: a fix should not move these
    without a reason;
  - gold cases whose verdict changed.

A problem is identified without its seed, so the same problem met on different
deals counts once: a gap or sanity flag by (code, NS auction), an overlap by
(winner path, loser path), a shadowed bid by its path, a failed gold case by its id.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from tcwsim.audit import core, gold
from tcwsim.audit.report import seq, sym


@dataclass(frozen=True)
class Problem:
    kind: str           # flag code | overlap | shadowed | gold
    key: tuple
    text: str


@dataclass
class Side:
    doc: Any
    summary: core.Summary
    boards: dict[int, core.Board]
    golds: list[gold.GoldResult] | None


@dataclass
class Diff:
    old: Side
    new: Side
    n: int
    seed0: int
    gone: list[Problem] = field(default_factory=list)
    added: list[Problem] = field(default_factory=list)
    changed: list[int] = field(default_factory=list)          # seeds whose auction changed
    clean_changed: list[int] = field(default_factory=list)    # ... that had no flag in OLD
    gold_changed: list[tuple[gold.GoldResult, gold.GoldResult]] = field(default_factory=list)


def problems(s: core.Summary, golds: list[gold.GoldResult] | None) -> dict[tuple, Problem]:
    out: dict[tuple, Problem] = {}
    for code, boards in s.flags.items():
        for b in boards:
            k = (code, b.key)
            out.setdefault(k, Problem(code, k, f"{code}：{seq(b.ns_bids)}（種子 {b.seed}）"))
    for (win, lose), p in s.pairs.items():
        k = ("overlap", win, lose)
        out[k] = Problem("overlap", k, f"{seq(lose)} 被 {sym(win[-1])} 搶先（{p.count} 手）")
    for info, m, ch in s.shadowed():
        k = ("shadowed", info.path)
        out[k] = Problem("shadowed", k, f"{seq(info.path)} 幾乎叫不到（符合 {m}、叫到 {ch}）")
    for g in golds or []:
        if g.tag == "XX":
            k = ("gold", g.case)
            out[k] = Problem("gold", k, f"標準答案 {g.case}：{g.why}")
    return out


def _side(path: str | Path, n: int, seed0: int, dealer: str, gold_path) -> Side:
    doc = core.load(path)
    s = core.Summary(str(path))
    boards = {}
    for i in range(n):
        b = core.analyse(doc, seed0 + i, dealer)
        s.add(b)
        boards[b.seed] = b
    return Side(doc, s, boards, gold.check(doc, gold_path) if gold_path else None)


def compare(old_path, new_path, n: int, seed0: int = 1, dealer: str = "N",
            gold_path=None) -> Diff:
    old = _side(old_path, n, seed0, dealer, gold_path)
    new = _side(new_path, n, seed0, dealer, gold_path)
    d = Diff(old, new, n, seed0)
    po, pn = problems(old.summary, old.golds), problems(new.summary, new.golds)
    d.gone = [po[k] for k in po if k not in pn]
    d.added = [pn[k] for k in pn if k not in po]
    for seed, bo in old.boards.items():
        if bo.auction != new.boards[seed].auction:
            d.changed.append(seed)
            if not bo.flags:
                d.clean_changed.append(seed)
    if old.golds and new.golds:
        d.gold_changed = [(a, b) for a, b in zip(old.golds, new.golds, strict=True)
                          if (a.tag, a.got) != (b.tag, b.got)]
    return d


def _gold_score(golds) -> str:
    if not golds:
        return "—"
    ok = sum(g.tag != "XX" for g in golds)
    return f"{ok}/{len(golds)}"


def render(d: Diff, top: int = 30) -> str:
    kinds = Counter(p.kind for p in d.gone), Counter(p.kind for p in d.added)
    lines = [
        "# 健檢比較", "",
        f"- 舊版：`{Path(d.old.summary.doc_path).name}`",
        f"- 新版：`{Path(d.new.summary.doc_path).name}`",
        f"- 同一批牌：種子 {d.seed0}–{d.seed0 + d.n - 1}（{d.n:,} 副）", "",
        "| 項目 | 舊版 | 新版 |", "| --- | ---: | ---: |",
        f"| 標準答案通過 | {_gold_score(d.old.golds)} | {_gold_score(d.new.golds)} |",
        f"| 幾乎叫不到的叫品 | {len(d.old.summary.shadowed())} | {len(d.new.summary.shadowed())} |",
        f"| 重疊組數 | {len(d.old.summary.pairs)} | {len(d.new.summary.pairs)} |",
        *(f"| 旗標 {c} | {len(d.old.summary.flags.get(c, []))} | "
          f"{len(d.new.summary.flags.get(c, []))} |"
          for c in sorted(set(d.old.summary.flags) | set(d.new.summary.flags))),
        "",
        f"- 消失的問題 {len(d.gone)}（{_kinds(kinds[0])}）；新的問題 {len(d.added)}（{_kinds(kinds[1])}）",
        (f"- 叫序改變 {len(d.changed):,} 副；其中舊版**沒有任何旗標**卻改變的 "
         f"{len(d.clean_changed):,} 副"), "",
        "## 1. 消失的問題", "", *(_list(d.gone, top)), "",
        "## 2. 新的問題", "", *(_list(d.added, top)), "",
        "## 3. 標準答案結果改變", "",
    ]
    if d.gold_changed:
        lines += ["| 題 | 舊 | 新 | 新版叫序 |", "| --- | --- | --- | --- |"]
        lines += [f"| {a.case} | {a.tag} | {b.tag} | {seq(b.got)} |" for a, b in d.gold_changed]
    else:
        lines.append("（無）")
    lines += ["", f"## 4. 舊版沒有旗標、叫序卻改變的牌（前 {top} 副）", ""]
    if d.clean_changed:
        lines += ["| 種子 | 舊版 | 新版 |", "| ---: | --- | --- |"]
        for seed in d.clean_changed[:top]:
            lines.append(f"| {seed} | {seq(d.old.boards[seed].ns_bids)} | "
                         f"{seq(d.new.boards[seed].ns_bids)} |")
    else:
        lines.append("（無）")
    lines += ["", "改變的牌可以用 `tcwsim audit 定義檔 --show 種子` 逐叫重看。", ""]
    return "\n".join(lines)


def _kinds(c: Counter) -> str:
    return "、".join(f"{k} {v}" for k, v in c.most_common()) or "無"


def _list(ps: list[Problem], top: int) -> list[str]:
    if not ps:
        return ["（無）"]
    out = [f"- {p.text}" for p in ps[:top]]
    if len(ps) > top:
        out.append(f"- ……另 {len(ps) - top} 項")
    return out
