"""Situation study: one fixed start, several candidate calls (plan R1-9, SIT-01..07).

North opens 1M, East passes, South makes each candidate call in turn; afterwards
North-South follow the definition (or a study rule) and East-West the opponent rules.
Every board is bid for every candidate, layer, style and vulnerability, so the
candidates can be compared pairwise on the same boards.

Study rules (ported from the 2026-12-04 5332 study, ``ccwLog/1204-1H5332.py``), all
given to the engine as hooks, so the engine itself stays generic:
  - South's points: only South's hand is valued with the study's point count (e.g.
    useful points: queen/jack in the doubleton not counted). North and East-West
    count as usual (``DefinitionBidder.hcp_override`` keyed by South's hand).
  - After South passes: the public state marks the response as "Pass" so West may
    balance; North-South then follow ``pass_continuation``. Its limits (North needs
    six of the major; three level only with 16+ points) apply only to this
    re-competition after South's pass.
  - After a single raise (2M): when East-West have bid, North does not bid more of
    the major than the law allows unless already headed for game, counting South
    for exactly three-card support; there is no point condition here (the contest
    rules were written for four-card support; 2M only promises three).

These are research rules kept to replay the 12/04 study (C3, 2026-12-05); the
partnership's own agreements are reviewed separately.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

from tcwsim.engine import situation as S
from tcwsim.engine.hand import VULS, Hand, parse_deal
from tcwsim.engine.public import Public, legal_cheapest, level
from tcwsim.engine.system import DefinitionBidder
from tcwsim.experiment.scoring import pair_board
from tcwsim.experiment.tables import table_run
from tcwsim.report import records as R

LAYER = {"quiet": 1, "contest": 2}


# ------------------------------------------------------------------ study rules
def useful_points(h: Hand) -> int:
    """HCP minus a queen (2) or jack (1) in the doubleton (12/04 study; 5-3-3-2 only)."""
    short = next(v for v in h.suits.values() if len(v) == 2)
    return h.hcp - 2 * ("Q" in short) - ("J" in short)


SOUTH_POINTS: dict[str, Callable[[Hand], int]] = {"hcp": lambda h: h.hcp,
                                                  "useful_5332": useful_points}


def pass_continuation(pub: Public, seat: str, me: Hand) -> str:
    """After South's pass and West's balance: North shows a long major, South raises
    once later, up to the three level (12/04)."""
    a = pub.auction
    if pub.did(seat, "bid") or (a.last_bid()[1] in "NS" and a.double_state() == 0):
        return "P"
    bid = legal_cheapest(pub, pub.M)
    limit = 3
    if seat == "N":
        if me.n(pub.M) < 6:
            return "P"
        limit = 3 if me.hcp >= 16 else 2
    return bid if bid and level(bid) <= limit else "P"


@dataclass
class StudyHooks:
    major: str
    first: str
    pass_rule: bool = True
    single_raise_rule: bool = True

    def after_prefix(self, pub: Public) -> None:
        if self.first == "P":
            pub.R = "Pass"            # keeps West's balancing; not a bbDsl path

    def before(self, pub: Public, seat: str, me: Hand, mem: dict):
        if self.first == "P" and self.pass_rule and seat in "NS":
            return pass_continuation(pub, seat, me), "pass_continuation"
        return None

    def after(self, pub: Public, seat: str, me: Hand, mem: dict, call: str) -> str:
        M = self.major
        if (self.single_raise_rule and self.first == f"2{M}" and seat == "N" and pub.interfered
                and pub.auction.last_bid()[1] in "EW" and call.endswith(M)
                and not mem.get("game") and level(call) > me.n(M) + 3 - 6):
            return "P"
        return call


def bid_situation(hands: dict[str, Hand], ns: DefinitionBidder, major: str, first: str,
                  layer: str, vul: str, style: str, mode: str = "strict",
                  hooks: StudyHooks | None = None) -> S.BoardRun:
    h = hooks or StudyHooks(major, first)
    return S.bid_board(hands, ns, LAYER[layer], vul, style, mode=mode,
                       prefix=[f"1{major}", "P", first], hooks=h)


# ------------------------------------------------------------------ run
@dataclass
class SitBoard:
    board: str
    pbn: str
    bin: str                  # point band of South (study's points)
    styles: list[str]         # styles in which East passes over 1M
    dd: dict


@dataclass
class SitResult:
    mode: str
    candidates: list[str]
    tables: list[R.TableRun] = field(default_factory=list)
    pairs: list[R.PairBoard] = field(default_factory=list)
    flags: Counter = field(default_factory=Counter)
    changed: Counter = field(default_factory=Counter)   # (cand, layer, style) -> tables

    def cell_pairs(self, a: str, b: str, layer: str, style: str, bin_: str | None = None):
        return [p for p in self.pairs if p.cand == b and p.base == a and p.layer == layer
                and p.style == style and (bin_ is None or p.tags.get("bin") == bin_)]


def run(boards: list[SitBoard], ns: DefinitionBidder, major: str, candidates: list[str], *,
        layers: list[str], styles: list[str], mode: str = "strict",
        south_points: str = "hcp", experiment: str = "", batch: str = "",
        keep_tables: bool = True) -> SitResult:
    res = SitResult(mode, list(candidates))
    pts = SOUTH_POINTS[south_points]
    for bd in boards:
        hands = parse_deal(bd.pbn)
        ns.hcp_override[hands["S"].pbn()] = pts(hands["S"])
        for layer in layers:
            for style in styles:
                if style not in bd.styles:
                    continue
                tabs = {}
                for c in candidates:
                    once = (bid_situation(hands, ns, major, c, layer, "none", style, mode)
                            if layer == "quiet" else None)
                    runs = [once or bid_situation(hands, ns, major, c, layer, v, style, mode)
                            for v in VULS]
                    for r in (runs[:1] if once else runs):   # quiet: one auction, four scores
                        res.flags.update(r.flags)
                        if any(x.layer == "hook" and x.rule_id.startswith("after:")
                               for x in r.trace):
                            res.changed[(c, layer, style)] += 1   # study rule changed a call
                    tabs[c] = [table_run(r, dd=bd.dd, vul=v, pbn=bd.pbn, arm=c, layer=layer,
                                         style=style, mode=mode, experiment=experiment,
                                         batch=batch, board_id=bd.board)
                               for r, v in zip(runs, VULS, strict=True)]
                    if keep_tables:
                        res.tables += tabs[c]
                for i, a in enumerate(candidates):
                    for b in candidates[i + 1:]:
                        res.pairs.append(pair_board(tabs[a], tabs[b], {"bin": bd.bin}))
        ns.hcp_override.pop(hands["S"].pbn(), None)
    return res


# ------------------------------------------------------------------ report
def pair_table(res: SitResult, layer: str, style: str, bins: list[str] | None = None,
               bin_freq: dict[str, float] | None = None) -> str:
    """Pairwise differences: valid boards, mean per occurrence, per-24 (or 未估)."""
    rows = ["| 點段 | 候選甲 | 候選乙 | 有效副數 | 不完整 | 乙減甲（每次發生） | 每 24 副 |",
            "| --- | --- | --- | ---: | ---: | ---: | --- |"]
    for bin_ in bins or [None]:
        for i, a in enumerate(res.candidates):
            for b in res.candidates[i + 1:]:
                ps = res.cell_pairs(a, b, layer, style, bin_)
                v = [p.d_mean for p in ps if p.complete]
                mean = f"{np.mean(v):+.3f}" if v else "—"
                p24 = (f"{24 * bin_freq[bin_] * np.mean(v):+.3f}"
                       if v and bin_freq and bin_ in bin_freq else "未估")
                rows.append(f"| {bin_ or '全部'} | {_c(a)} | {_c(b)} | {len(v):,} | "
                            f"{len(ps) - len(v):,} | {mean} | {p24} |")
    return "\n".join(rows)


def best_two(res: SitResult, layer: str, style: str, bin_: str | None = None) -> str:
    """Best vs second best, on the boards where both are complete (same boards)."""
    means = {}
    for c in res.candidates:
        vals = []
        for o in res.candidates:
            if o == c:
                continue
            for p in (res.cell_pairs(o, c, layer, style, bin_) or []):
                if p.complete:
                    vals.append(p.d_mean)
            for p in (res.cell_pairs(c, o, layer, style, bin_) or []):
                if p.complete:
                    vals.append(-p.d_mean)
        means[c] = np.mean(vals) if vals else float("-inf")
    order = sorted(means, key=lambda c: -means[c])
    if len(order) < 2:
        return "（候選不足兩個）"
    a, b = order[0], order[1]
    ps = res.cell_pairs(a, b, layer, style, bin_) or res.cell_pairs(b, a, layer, style, bin_)
    sign = 1 if ps and ps[0].base == a else -1
    v = [sign * -p.d_mean for p in ps if p.complete]     # best minus second best
    return (f"最佳 {_c(a)}、次佳 {_c(b)}：在兩者都完整的 {len(v):,} 副上，"
            f"{_c(a)} 平均多 {np.mean(v):+.3f} IMP（每次發生）" if v else "（沒有共同完整的牌）")


def _c(call: str) -> str:
    return "Pass" if call == "P" else call


def report(res: SitResult, layers: list[str], styles: list[str], bins: list[str] | None,
           title: str, bin_freq: dict[str, float] | None = None) -> str:
    lines = [f"# {title} 最小報告", "", f"- 模式：{res.mode}；候選：{'、'.join(map(_c, res.candidates))}",
             f"- 旗標：{dict(res.flags) or '無'}", ""]
    if res.changed:
        lines += ["## 改約（研究規則改掉了定義檔或競叫規則的叫品）", "",
                  "| 候選 | 層 | 風格 | 桌數 |", "| --- | --- | --- | ---: |",
                  *(f"| {_c(c)} | {la} | {st} | {n:,} |"
                    for (c, la, st), n in sorted(res.changed.items())), ""]
    for layer in layers:
        for style in styles:
            lines += [f"## {layer}／{style}", "", pair_table(res, layer, style, bins, bin_freq), "",
                      best_two(res, layer, style), ""]
    if not bin_freq:
        lines += ["每 24 副欄「未估」：沒有提供各點段在自然牌中的頻率。", ""]
    return "\n".join(lines)
