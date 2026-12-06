"""Variant study: run base and candidates on the same opportunities (plan R1-8, VAR-01..14).

For every opportunity board, arm, layer, style and vulnerability one table is bid
and scored (``TableRun``), and each candidate is paired with the base (``PairBoard``).
Layers: ``quiet`` (East-West pass; the auction does not depend on vulnerability, so
it is bid once and scored four times) and ``contest`` (East-West follow
``opponents.after_1M`` in each style, on the boards where East passes over 1M in
that style).

Shortcut ``first_response`` skips a board for a candidate only when its result is
provably the same as the base's:
  - same opening and first response (calls before the divergence point);
  - the definition subtree under that response is identical (later calls, their
    forcing status and public meanings), and the opening and response nodes have the
    same meaning;
  - no study hooks (external overrides) and the same contest rules (one engine).
Otherwise the board is run. A skipped candidate is not bid: its tables are copies of
the base's, so its pair is exactly what a full run gives (0 where scorable; where the
base table is unscorable the pair is unscorable too, never a free 0). The base is
always bid. The report keeps four columns: possibly affected (run), first difference
found, proven identical (skipped), undeterminable (unscorable).

Engine (R2-8): ``situation`` (default) is the R1 engine of the 1M studies;
``uninterfered`` bids the quiet layer with the general engine (North deals,
East-West pass, bbDsl overrides for seat and vulnerability applied, shared fallback
v1). The general engine may bid differently by vulnerability, so it bids each
vulnerability; it has no contest layer and no study hooks.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np

from tcwsim.engine import situation as S
from tcwsim.engine import uninterfered as U
from tcwsim.engine.hand import VULS, parse_deal
from tcwsim.engine.system import DefinitionBidder
from tcwsim.experiment.scoring import pair_board
from tcwsim.experiment.tables import table_run
from tcwsim.report import records as R
from tcwsim.stats.freq_ci import Interval, missing_summary, per24_interval

LAYER = {"quiet": 1, "contest": 2}
ALL = "全部"


# ------------------------------------------------------------------ shortcut proof
def _strip(x: Any) -> Any:
    if isinstance(x, dict):
        return {k: _strip(v) for k, v in x.items() if k != "notes"}
    if isinstance(x, list):
        return [_strip(v) for v in x]
    return x


def _node(doc, path: list[str]):
    from tcwsim.audit.core import se
    return se._navigate_tree(doc, path)


def node_key(doc, path: list[str], children: bool = True) -> str:
    """Hash of a definition node (its subtree when ``children``), review notes left out."""
    n = _node(doc, path)
    if n is None:
        return "-"
    d = _strip(n.model_dump(mode="json", exclude_none=True))
    if not children:
        d = {k: v for k, v in d.items() if k not in ("responses", "continuations")}
    return hashlib.sha256(json.dumps(d, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class Shortcut:
    """Decides, per candidate and (opening, first response), whether skipping is proven."""

    def __init__(self, base: DefinitionBidder, cands: dict[str, DefinitionBidder]):
        self.base, self.cands = base, cands
        self._memo: dict[tuple, bool] = {}

    def same_after(self, cand: str, op: str, resp: str) -> bool:
        k = (cand, op, resp)
        if k not in self._memo:
            b, c = self.base.doc, self.cands[cand].doc
            self._memo[k] = (node_key(b, [op], False) == node_key(c, [op], False)
                             and node_key(b, [op, resp]) == node_key(c, [op, resp]))
        return self._memo[k]


# ------------------------------------------------------------------ data
@dataclass
class Board:
    board: int
    pbn: str
    M: str
    resp: str                       # base first response (bbDsl spelling)
    east: dict[str, str]            # style -> East's first action ("" = pass)
    div: list[str]                  # candidates whose first calls differ
    dd: dict | None = None

    @classmethod
    def from_row(cls, row, dd: dict | None) -> Board:
        g = row if isinstance(row, dict) else row.__dict__
        return cls(g["board"], g["pbn"], g["M"], g["resp"], g["east"], list(g["div"]), dd)


@dataclass
class Cell:
    """Counts for one (candidate, layer, style)."""
    O: int = 0
    run: int = 0
    proven_zero: int = 0
    first_diff: int = 0
    unscorable: int = 0


@dataclass
class VarResult:
    experiment: str
    batch: str
    mode: str
    shortcut: str
    n_natural: int | None
    tables: list[R.TableRun] = field(default_factory=list)
    pairs: list[R.PairBoard] = field(default_factory=list)
    cells: dict[tuple[str, str, str], Cell] = field(default_factory=dict)
    zeros: dict[tuple[str, str, str], list[int]] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    deals: dict[str, str] = field(default_factory=dict)      # board id -> PBN

    def values(self, cand: str, layer: str, style: str) -> tuple[list[float], list[R.PairBoard]]:
        """Values of the complete boards of the cell, and all its pairs."""
        ps = [p for p in self.pairs if (p.cand, p.layer, p.style) == (cand, layer, style)]
        return [p.d_mean for p in ps if p.complete], ps

    def per24(self, cand: str, layer: str, style: str, seed: int = 0) -> Interval | None:
        v, _ = self.values(cand, layer, style)
        if not v:
            return None
        cell = self.cells[(cand, layer, style)]
        return per24_interval(v, cell.O, self.n_natural, np.random.default_rng(seed))


# ------------------------------------------------------------------ run
def _styles_for(layer: str, styles: list[str]) -> list[str]:
    return [ALL] if layer == "quiet" else list(styles)


ENGINES = ("situation", "uninterfered")


def _bid(hands, ns, layer, vul, style, mode, hooks, engine="situation"):
    if engine == "uninterfered":
        t = U.bid_table(hands, ns, "N", vul, mode=mode)
        return S.BoardRun(list(t.calls), t.contract, t.trace, t.state, t.reason, False, [],
                          list(t.flags))
    return S.bid_board(hands, ns, LAYER[layer], vul, "保守" if style == ALL else style,
                       mode=mode, hooks=hooks)


def run(boards: list[Board], base: DefinitionBidder, cands: dict[str, DefinitionBidder], *,
        layers: list[str], styles: list[str], mode: str = "strict", shortcut: str = "none",
        hooks: Any = None, experiment: str = "", batch: str = "",
        n_natural: int | None = None, keep_tables: bool = True,
        progress: Callable[[int], None] | None = None,
        engine: str = "situation") -> VarResult:
    if engine not in ENGINES:
        raise ValueError(engine)
    if engine == "uninterfered" and (layers != ["quiet"] or hooks is not None):
        raise ValueError("the uninterfered engine runs the quiet layer only, without hooks")
    res = VarResult(experiment, batch, mode, shortcut, n_natural)
    sc = Shortcut(base, cands) if shortcut == "first_response" else None
    if sc is not None and hooks is not None:
        res.notes.append("有研究掛鉤（外部續叫覆寫），加速被拒，全部照跑")
        sc = None
    for layer in layers:
        for style in _styles_for(layer, styles):
            for c in cands:
                res.cells[(c, layer, style)] = Cell()
                res.zeros[(c, layer, style)] = []
    for k, bd in enumerate(boards):
        hands = parse_deal(bd.pbn)
        res.deals[str(bd.board)] = bd.pbn
        for layer in layers:
            for style in _styles_for(layer, styles):
                if style != ALL and bd.east.get(style):
                    continue                       # East acts: not an opportunity here
                todo, same = [], []
                for c in cands:
                    res.cells[(c, layer, style)].O += 1
                    proven = (sc is not None and c not in bd.div
                              and sc.same_after(c, f"1{bd.M}", bd.resp))
                    (same if proven else todo).append(c)
                arms = {"base": base, **{c: cands[c] for c in todo}}
                tabs: dict[str, list[R.TableRun]] = {}
                for arm, ns in arms.items():
                    once = _bid(hands, ns, layer, "none", style, mode, hooks) \
                        if layer == "quiet" and engine == "situation" else None
                    tabs[arm] = [
                        table_run(once or _bid(hands, ns, layer, v, style, mode, hooks, engine),
                                  dd=bd.dd or {}, vul=v, pbn=bd.pbn, arm=arm, layer=layer,
                                  style=style, mode=mode, experiment=experiment, batch=batch,
                                  board_id=str(bd.board))
                        for v in VULS]
                    if keep_tables:
                        res.tables += tabs[arm]
                for c in same:                     # proven identical: copy, do not bid
                    tabs[c] = [replace(x, arm=c, trace=[]) for x in tabs["base"]]
                    res.cells[(c, layer, style)].proven_zero += 1
                    res.zeros[(c, layer, style)].append(bd.board)
                for c in todo + same:
                    cell = res.cells[(c, layer, style)]
                    cell.run += c in todo
                    pb = pair_board(tabs["base"], tabs[c], {"M": bd.M, "resp": bd.resp,
                                                            "proven": c in same})
                    res.pairs.append(pb)
                    cell.first_diff += pb.first_diff is not None
                    cell.unscorable += not pb.complete
        if progress:
            progress(k + 1)
    return res


# ------------------------------------------------------------------ report
def main_table(res: VarResult, cands: list[str], layers: list[str], styles: list[str]) -> str:
    rows = [("| 候選 | 層 | 風格 | 機會 O | 可能受影響（照跑） | 實際首次分歧 | 已證相同（未另叫） | "
             "不可判定 | 每 24 副淨 IMP（95% 區間） | 每次發生平均 |"),
            "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: |"]
    for c in cands:
        for layer in layers:
            for style in _styles_for(layer, styles):
                cell = res.cells[(c, layer, style)]
                v, ps = res.values(c, layer, style)
                iv = res.per24(c, layer, style)
                miss = missing_summary(ps) if ps else None
                p24 = (f"{iv.est:+.3f}（{iv.lo:+.3f}～{iv.hi:+.3f}）" if iv and res.n_natural
                       else "—")
                occ = f"{np.mean(v):+.3f}" if v else "—"
                if miss and miss.complete < miss.total:
                    occ += f"（不完整 {miss.total - miss.complete} 副）"
                rows.append(f"| {c} | {layer} | {style} | {cell.O:,} | {cell.run:,} | "
                            f"{cell.first_diff:,} | {cell.proven_zero:,} | {cell.unscorable:,} | "
                            f"{p24} | {occ} |")
    return "\n".join(rows)


def example(res: VarResult, cand: str, layer: str, style: str) -> str:
    """The board with the largest |d| in the cell, both tables call by call."""
    ps = [p for p in res.pairs if (p.cand, p.layer, p.style) == (cand, layer, style)
          and p.complete and p.d_mean]
    if not ps:
        return "（這一格沒有非零的牌）"
    p = max(ps, key=lambda x: (abs(x.d_mean), x.board_id))
    t = {(x.arm, x.vul): x for x in res.tables
         if x.board_id == p.board_id and x.layer == layer and x.style == style}
    out = [f"牌號 {p.board_id}（指紋 {p.fingerprint}），平均 {p.d_mean:+.2f} IMP", "",
           "| 身價 | 基準合約 | 分 | 候選合約 | 分 | IMP |",
           "| --- | --- | ---: | --- | ---: | ---: |"]
    for cell in p.cells:
        a, b = t.get(("base", cell.vul)), t.get((cand, cell.vul))
        if a is None or b is None:
            continue
        out.append(f"| {cell.vul} | {a.contract or '流局'} {a.declarer} | {a.ns_score} | "
                   f"{b.contract or '流局'} {b.declarer} | {b.ns_score} | {cell.d:+d} |")
    big = max((c for c in p.cells if c.d is not None), key=lambda c: abs(c.d))
    for arm, name in (("base", "基準"), (cand, f"候選 {cand}")):
        x = t.get((arm, big.vul))
        if x is not None:
            out += ["", f"{name}叫序（身價 {big.vul}）：", "", *_auction_table(x.calls)]
    return "\n".join(out)


def _auction_table(calls: list[str]) -> list[str]:
    """次序｜北｜東｜南｜西, dealer North, "=" for the final passes."""
    from tcwsim.bidding.auction import Auction

    a = Auction(dealer="N")
    a.calls = list(calls)
    return a.table()


def report(res: VarResult, cands: list[str], layers: list[str], styles: list[str],
           title: str = "") -> str:
    kinds = Counter(c.reason for p in res.pairs for c in p.cells if c.d is None)
    lines = [f"# {title or res.experiment} 最小報告", "",
             f"- 模式：{res.mode}；加速：{res.shortcut}；自然副數 N：{res.n_natural or '—'}",
             *(f"- {n}" for n in res.notes), "",
             "## 主表", "", main_table(res, cands, layers, styles), "",
             ("每 24 副淨 IMP = 24 ×（機會數 / N）× 機會上的平均。已證相同的牌不另叫，"
              "直接沿用基準桌：基準可評分就是 0，不可評分就同樣不可評分。"), ""]
    if kinds:
        lines += ["## 不可評分的原因", "", "| 原因 | 格數 |", "| --- | ---: |",
                  *(f"| {k} | {n:,} |" for k, n in kinds.most_common()), ""]
    lines += ["## 牌例（差距最大的一副）", ""]
    for c in cands:
        layer = layers[-1]
        style = _styles_for(layer, styles)[0]
        lines += [f"### {c}／{layer}／{style}", "", example(res, c, layer, style), ""]
    return "\n".join(lines)


# ------------------------------------------------------------------ files
def save(res: VarResult, folder, cands: list[str], layers: list[str], styles: list[str],
         title: str = "") -> None:
    """tables.jsonl.gz, pairs.jsonl.gz, cells.json and the minimal report."""
    from pathlib import Path

    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    R.write_jsonl(folder / "tables.jsonl.gz", res.tables)
    R.write_jsonl(folder / "pairs.jsonl.gz", res.pairs)
    meta = {"experiment": res.experiment, "batch": res.batch, "mode": res.mode,
            "shortcut": res.shortcut, "n_natural": res.n_natural, "notes": res.notes,
            "deals": res.deals,
            "cands": cands, "layers": layers, "styles": styles,
            "cells": [{"cand": c, "layer": la, "style": st, **cell.__dict__}
                      for (c, la, st), cell in res.cells.items()],
            "zeros": [{"cand": c, "layer": la, "style": st, "boards": b}
                      for (c, la, st), b in res.zeros.items()]}
    (folder / "cells.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n",
                                       encoding="utf-8")
    (folder / "report.md").write_text(report(res, cands, layers, styles, title), encoding="utf-8")


def load(folder) -> tuple[VarResult, dict]:
    from pathlib import Path

    folder = Path(folder)
    meta = json.loads((folder / "cells.json").read_text(encoding="utf-8"))
    res = VarResult(meta["experiment"], meta["batch"], meta["mode"], meta["shortcut"],
                    meta["n_natural"], notes=meta["notes"], deals=meta.get("deals", {}))
    res.tables = list(R.read_jsonl(folder / "tables.jsonl.gz"))
    res.pairs = list(R.read_jsonl(folder / "pairs.jsonl.gz"))
    for c in meta["cells"]:
        key = (c.pop("cand"), c.pop("layer"), c.pop("style"))
        res.cells[key] = Cell(**c)
    for z in meta["zeros"]:
        res.zeros[(z["cand"], z["layer"], z["style"])] = z["boards"]
    return res, meta


def show(res: VarResult, board_id: str, cand: str, layer: str, style: str) -> str:
    """Both tables of one board call by call, with the rule behind each call."""
    ts = {(t.arm, t.vul): t for t in res.tables
          if t.board_id == str(board_id) and t.layer == layer and t.style == style}
    if not ts:
        return f"找不到牌號 {board_id}（{layer}／{style}）"
    out = [f"# 牌號 {board_id}　{cand} 對 base　{layer}／{style}", ""]
    for vul in VULS:
        for arm in ("base", cand):
            t = ts.get((arm, vul))
            if t is None:
                continue
            score = t.ns_score if t.scorable else f"不可評分（{t.reason}）"
            out += [f"## {vul}　{arm}：{t.contract or '流局'} {t.declarer}，南北 {score}", "",
                    "| 次序 | 家 | 叫品 | 想叫 | 來源 | 規則 | 狀態 | 意義 |",
                    "| ---: | --- | --- | --- | --- | --- | --- | --- |"]
            for i, c in enumerate(t.trace, 1):
                out.append(f"| {i} | {c.seat} | {c.call} | {c.intent if c.intent != c.call else ''} | "
                           f"{c.layer} | {c.rule_id} | {c.status} | {c.meaning} |")
            if not t.trace:
                out.append(f"| — | — | {' '.join(t.calls)} | | 沿用基準桌（已證相同） | | | |")
            out.append("")
    return "\n".join(out)
