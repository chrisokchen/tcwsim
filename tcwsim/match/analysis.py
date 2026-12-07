"""Situations, outcomes and paired comparisons for match format A
(plan R3-2, R3-4, R3-5; PRD SYS-02 to SYS-06).

Situations (SYS-02) are read from the cards, never from the calls, so the same
hand lands in the same class whichever system bids it (a 17-point balanced hand
is one class whether it opens 1NT or 1♣). The class hand is the first
North-South hand to speak if it has 11+ HCP, otherwise its partner if that one
has 11+, otherwise "both 10 or less". Other views, each a separate table because
overlapping classes cannot be added (SYS-04): North-South combined HCP and fit,
seat of the class hand, vulnerability.

Outcomes are labelled separately from situations: same contract, slam or not,
game or not, bid or passed out, other strain, other level, other declarer.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from tcwsim.dd.score import imps
from tcwsim.engine.hand import parse_deal

SEATS = "NESW"
HCP_BANDS = ((0, 10, "≤10"), (11, 12, "11–12"), (13, 14, "13–14"), (15, 17, "15–17"),
             (18, 19, "18–19"), (20, 21, "20–21"), (22, 40, "22+"))
NS_BANDS = ((0, 19, "≤19"), (20, 22, "20–22"), (23, 25, "23–25"), (26, 28, "26–28"),
            (29, 32, "29–32"), (33, 40, "33+"))
GAME = {"C": 5, "D": 5, "H": 4, "S": 4, "N": 3}
_REL = {"none": "none", "both": "both", "NS": "us", "EW": "them"}
WEAK = "兩家都 10 點以下"


def band(x: int, bands=HCP_BANDS) -> str:
    return next(name for lo, hi, name in bands if lo <= x <= hi)


def shape_class(lens: list[int]) -> str:
    s = sorted(lens, reverse=True)
    if s in ([4, 3, 3, 3], [4, 4, 3, 2], [5, 3, 3, 2]):
        return "平均"
    if s in ([5, 4, 2, 2], [6, 3, 2, 2]):
        return "半平均"
    if s == [4, 4, 4, 1]:
        return "4441"
    if s[0] >= 6 and s[1] <= 3:
        return "單套"
    return "雙套"


@dataclass(frozen=True)
class Features:
    situation: str      # class hand: who, HCP band, shape (or WEAK)
    who: str            # 首家 / 同伴 / 都弱
    seat: int           # calling position of the class hand, 1..4
    ns_hcp: str
    fit: str
    vul: str            # none / us / them / both, North-South's view


def features(pbn: str, dealer: str, vul: str) -> Features:
    hands = parse_deal(pbn)
    order = [SEATS[(SEATS.index(dealer) + k) % 4] for k in range(4)]
    first = next(s for s in order if s in "NS")
    partner = "S" if first == "N" else "N"
    if hands[first].hcp >= 11:
        who, key = "首家", first
    elif hands[partner].hcp >= 11:
        who, key = "同伴", partner
    else:
        who, key = "都弱", first
    h = hands[key]
    situation = WEAK if who == "都弱" else f"{who} {band(h.hcp)} {shape_class(h.lengths())}"
    both = [hands["N"].n(s) + hands["S"].n(s) for s in "SHDC"]
    fit = ("高花配合" if max(both[:2]) >= 8 else "低花配合" if max(both[2:]) >= 8
           else "無八張配合")
    return Features(situation, who, order.index(key) + 1,
                    band(hands["N"].hcp + hands["S"].hcp, NS_BANDS), fit, _REL[vul])


# ------------------------------------------------------------------ outcomes
def kind(c: list | None) -> str:
    if c is None:
        return "全 Pass"
    level, strain = c[0], c[1]
    if level == 7:
        return "大滿貫"
    if level == 6:
        return "小滿貫"
    return "成局" if level >= GAME[strain] else "部分合約"


def outcome(ca: list | None, cb: list | None) -> str:
    """How the two final contracts differ (one label, first that applies)."""
    if ca == cb:
        return "同合約"
    ka, kb = kind(ca), kind(cb)
    if ka != kb:
        if "滿貫" in ka or "滿貫" in kb:
            return "滿貫與否"
        if "成局" in (ka, kb):
            return "成局與否"
        return "叫與不叫"
    if ca[1] != cb[1]:
        return "換門或 NT"
    if ca[0] != cb[0]:
        return "同門不同階"
    return "換莊家"


def best_ns(dd: dict) -> int:
    return max(dd[s][x] for s in "NS" for x in "CDHSN")


def table_flags(t: dict, dd: dict) -> tuple[bool, bool]:
    """(missed slam, went down) for a scorable table."""
    c = t["contract"]
    slam = c is not None and c[0] >= 6
    missed = not slam and best_ns(dd) >= 12
    down = c is not None and dd[c[3]][c[1]] < c[0] + 6
    return missed, down


def pre(t: dict) -> bool:
    """The table went through a working default (status containing 預)."""
    return any("預" in s for s in t["status"])


def verdict(lo: float, hi: float) -> str:
    """Direction of an interval: B better, A better, or undecided."""
    return "B" if lo > 0 else "A" if hi < 0 else "="


def seats_of(dealer: str, n: int) -> str:
    d = SEATS.index(dealer)
    return "".join(SEATS[(d + k) % 4] for k in range(n))


def divergence(a: dict, b: dict, dealer: str) -> tuple[int, str, str, str] | None:
    """First different call: (North-South call number from 1, calls before it,
    A's call, B's call); None when the auctions are equal. Both tables share the
    dealer, so the side's call number is the same in both."""
    ca, cb = a["calls"].split(), b["calls"].split()
    if ca == cb:
        return None
    i = next((k for k, (x, y) in enumerate(zip(ca, cb)) if x != y), min(len(ca), len(cb)))
    seats = seats_of(dealer, i)
    ns = sum(1 for s in seats if s in "NS")
    return (ns + 1, " ".join(ca[:i]), ca[i] if i < len(ca) else "—",
            cb[i] if i < len(cb) else "—")


# ------------------------------------------------------------------ pairing
@dataclass
class Row:
    i: int
    f: Features
    d: int | None               # IMP(B - A); None unless both tables are scorable
    missing: str                 # "" / "只有 A" / "只有 B" / "都不行"
    out: str                     # outcome label (scorable pairs only)
    div: tuple[int, str, str, str] | None
    pre_a: bool
    pre_b: bool


@dataclass
class Pair:
    a: str
    b: str
    rows: list[Row] = field(default_factory=list)

    @property
    def scored(self) -> list[Row]:
        return [r for r in self.rows if r.d is not None]


def pair(boards: list[dict[str, Any]], a: str, b: str,
         feats: dict[int, Features] | None = None) -> Pair:
    p = Pair(a, b)
    for bd in boards:
        ta, tb = bd["t"][a], bd["t"][b]
        f = feats[bd["i"]] if feats else features(bd["pbn"], bd["dealer"], bd["vul"])
        sa, sb = ta["score"], tb["score"]
        if sa is not None and sb is not None:
            d, miss, out = imps(sb - sa), "", outcome(ta["contract"], tb["contract"])
        else:
            d, out = None, ""
            miss = "只有 A" if sa is not None else "只有 B" if sb is not None else "都不行"
        p.rows.append(Row(bd["i"], f, d, miss, out, divergence(ta, tb, bd["dealer"]),
                          pre(ta), pre(tb)))
    return p


# ------------------------------------------------------------------ per system
@dataclass
class SystemStats:
    tables: int
    scorable: int
    fallback_tables: int
    reasons: Counter
    opened: int                  # tables where the side opened
    open_node: int               # ... with the opening from the definition
    two_fallback: int            # opened, and the fallback filled one of the opening
                                 # and next three side calls
    two_silent: int              # opened, no fallback there, but the side passed where
                                 # the definition says nothing
    clean: int                   # opened, no fallback, and bbDsl ran every condition
    missed_slam: int
    down: int
    pre: int
    node_calls: int = 0          # side calls taken from the definition
    tagged: int = 0              # ... whose node carries a status (R3-1)


def system_stats(boards: list[dict[str, Any]], name: str) -> SystemStats:
    s = SystemStats(len(boards), 0, 0, Counter(), 0, 0, 0, 0, 0, 0, 0, 0)
    for bd in boards:
        t = bd["t"][name]
        lay = t["layers"]
        if t["state"] == "unscorable":
            s.reasons[t["reason"]] += 1
        else:
            s.scorable += 1
            m, dn = table_flags(t, bd["dd"])
            s.missed_slam += m
            s.down += dn
        s.fallback_tables += t["state"] == "fallback"
        s.pre += pre(t)
        for code, st in zip(lay, t["status"]):
            if code == "n":
                s.node_calls += 1
                s.tagged += bool(st)
        side = [c for c, seat in zip(t["calls"].split(), seats_of(bd["dealer"], 99))
                if seat in "NS"]
        k = next((j for j, c in enumerate(side) if c != "P"), None)
        if k is not None:
            s.opened += 1
            s.open_node += lay[k:k + 1] == "n"
            first4 = lay[k:k + 4]          # opening and the next three side calls
            s.two_fallback += "f" in first4
            s.two_silent += "f" not in first4 and "p" in first4
            s.clean += "f" not in first4 and not t["skipped"]
    return s
