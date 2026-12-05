"""Opportunities and divergences for a 1M variant study (plan R1-6, VAR-03/04).

Counts, over ``n`` deals dealt from one seed with North the dealer:
  N  every deal
  O  opportunities: the base definition opens 1H/1S and South holds ``support``+
     cards in that major; also per opponent style, the opportunities where East
     passes over 1M (``after_1M.east_first_action``, the same function the engine
     uses: one rule for sampling and auction)
  D  divergences: opportunities where a candidate's first response (or opening)
     differs from the base's

and keeps the board numbers (index in the dealing order) of every O and D, per
style, so both layers of one style later run on the same boards.

Deals: ``tcwsim.deal.dealer.make_batch`` in batches of ``batch`` from
``numpy.random.default_rng(seed)``; a board number therefore depends on the batch
size, which is recorded with the result.
"""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

import numpy as np

from tcwsim.deal import predicates as P
from tcwsim.deal.dealer import make_batch
from tcwsim.engine.hand import Hand
from tcwsim.engine.system import DefinitionBidder
from tcwsim.opponents import after_1M

ALL = "全部"

# (south hand, major, base response) -> divergent? Only for replaying studies whose
# divergence was defined by a hand rule instead of a candidate definition (12/03).
RuleDivergence = Callable[[Hand, str, str], bool]


@dataclass
class FreqResult:
    deals: int
    seed: int
    batch: int
    support: int
    styles: tuple[str, ...]
    seconds: float = 0.0
    opp: Counter = field(default_factory=Counter)                     # major -> O
    opp_style: dict[str, Counter] = field(default_factory=dict)       # style -> major -> O
    div: dict[str, Counter] = field(default_factory=dict)             # cand -> major -> D
    div_style: dict[str, Counter] = field(default_factory=dict)       # style -> cand -> D
    rule_div: dict[str, Counter] = field(default_factory=dict)        # rule -> style|全部 -> D
    east_kind: dict[str, Counter] = field(default_factory=dict)       # style -> action -> n
    boards: dict[str, dict[str, list[int]]] = field(default_factory=dict)
    # boards["O"][style|全部], boards[cand][style|全部] -> board numbers

    @property
    def O(self) -> int:
        return sum(self.opp.values())

    def D(self, cand: str, style: str = ALL) -> int:
        return len(self.boards[cand][style])

    @classmethod
    def new(cls, deals: int, seed: int, batch: int, support: int, styles: Iterable[str],
            cands: Iterable[str], rules: Iterable[str] = ()) -> FreqResult:
        styles = tuple(styles)
        r = cls(deals, seed, batch, support, styles)
        r.opp_style = {s: Counter() for s in styles}
        r.div = {c: Counter() for c in cands}
        r.div_style = {s: Counter() for s in styles}
        r.rule_div = {k: Counter() for k in rules}
        r.east_kind = {s: Counter() for s in styles}
        keys = [ALL, *styles]
        r.boards = {"O": {k: [] for k in keys}, **{c: {k: [] for k in keys} for c in r.div}}
        return r

    def add(self, row: Row) -> None:
        passing = [s for s in self.styles if row.passes(s)]
        self.opp[row.M] += 1
        self.boards["O"][ALL].append(row.board)
        for s in self.styles:
            self.east_kind[s][row.east[s] or "Pass"] += 1
        for s in passing:
            self.opp_style[s][row.M] += 1
            self.boards["O"][s].append(row.board)
        for c in row.div:
            self.div[c][row.M] += 1
            self.boards[c][ALL].append(row.board)
            for s in passing:
                self.div_style[s][c] += 1
                self.boards[c][s].append(row.board)
        for k in row.rule_div:
            self.rule_div[k][ALL] += 1
            for s in passing:
                self.rule_div[k][s] += 1

    def to_json(self) -> dict:
        return {
            "deals": self.deals, "seed": self.seed, "batch": self.batch,
            "support": self.support, "styles": list(self.styles), "seconds": self.seconds,
            "opp": dict(self.opp), "opp_style": {s: dict(c) for s, c in self.opp_style.items()},
            "div": {k: dict(c) for k, c in self.div.items()},
            "div_style": {s: dict(c) for s, c in self.div_style.items()},
            "rule_div": {k: dict(c) for k, c in self.rule_div.items()},
            "east_kind": {s: dict(c) for s, c in self.east_kind.items()},
            "boards": self.boards, "east_rules": after_1M.VERSION,
        }


@dataclass
class Row:
    """One opportunity: board number, deal, opened major, East's first action per
    style ("" = pass), candidates whose first calls differ, hand rules that fire."""
    board: int
    pbn: str
    M: str
    resp: str
    east: dict[str, str]
    div: list[str]
    rule_div: list[str]

    def passes(self, style: str) -> bool:
        return not self.east[style]


def scan(b, offset: int, base: DefinitionBidder, cands: dict[str, DefinitionBidder], *,
         support: int = 4, styles: tuple[str, ...] = after_1M.STYLES,
         rules: dict[str, RuleDivergence] | None = None) -> list[Row]:
    """Opportunities in one batch; ``offset`` = board number of the batch's first deal."""
    rows = []
    for i in np.nonzero(P.v_may_be_1m_opportunity(b, support))[0]:
        north = P.hand_at(b, int(i), "N")
        op = base.intent(north, [])
        if op not in ("1H", "1S"):
            continue
        M = op[1]
        south = P.hand_at(b, int(i), "S")
        if south.n(M) < support:
            continue
        east = P.hand_at(b, int(i), "E")
        acts = {s: after_1M.east_first_action(east.lengths(), east.hcp, after_1M.MI[M], s)
                for s in styles}
        resp = base.intent(south, [op])
        div = [c for c, cb in cands.items()
               if cb.intent(north, []) != op or cb.intent(south, [op]) != resp]
        fired = [k for k, rule in (rules or {}).items() if rule(south, M, resp)]
        rows.append(Row(offset + int(i), b.pbn(int(i)), M, resp, acts, div, fired))
    return rows


def count(base: DefinitionBidder, cands: dict[str, DefinitionBidder], n: int, seed: int, *,
          support: int = 4, styles: tuple[str, ...] = after_1M.STYLES, batch: int = 100_000,
          rules: dict[str, RuleDivergence] | None = None,
          progress: Callable[[int, float], None] | None = None) -> FreqResult:
    rules = rules or {}
    r = FreqResult.new(n, seed, batch, support, styles, cands, rules)
    rng = np.random.default_rng(seed)
    seen = 0
    t0 = time.time()
    while seen < n:
        size = min(batch, n - seen)
        for row in scan(make_batch(rng, size), seen, base, cands, support=support,
                        styles=styles, rules=rules):
            r.add(row)
        seen += size
        if progress:
            progress(seen, time.time() - t0)
    r.seconds = round(time.time() - t0, 1)
    return r


def east_passes_all(east: Hand, major: str, styles=after_1M.STYLES) -> dict[str, bool]:
    """Per style: does East pass over 1M? (the sampling end of the shared rule)"""
    return {s: after_1M.east_passes(east, major, s) for s in styles}
