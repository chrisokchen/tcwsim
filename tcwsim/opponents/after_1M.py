# ruff: noqa: N999 - the module name follows the plan (opponents/after_1M.py)
"""East-West after North opens 1H/1S (ported from the 2026-12-03 study).

Version ``after_1M-v0.1``: provisional rules written for the 1M-4M study
(1203log §14). Thresholds are working defaults awaiting the partnership's review
(1203review-1M4M-layer2-30boards.md); every report names this version.

Interface (plan R1-5, opponents/base.py): a decision gets the seat's own hand and a
copy of the public state, nothing else. These rules need no private memory.

``east_first_action`` is the one shared entry for "does East act over 1M?". The
12/03 code had the same rule in two places (freq.east_acts for sampling, a forced
pass in the engine); taking only the engine half would let every East into the pool.
The sampler (``tcwsim.experiment.freq``) keeps a board in a style's opportunity
list only when this function says East passes; the engine passes for East on the
first round and names the rule ``east_first_pass``, or ``east_should_act`` when the
board did not come from that list (tests/unit/test_freq.py, witness boards).
"""

from __future__ import annotations

from tcwsim.bidding.auction import same_side
from tcwsim.engine.hand import SUITS, Hand
from tcwsim.engine.public import Public, legal_cheapest, level, partner

VERSION = "after_1M-v0.1"
STYLES = ("保守", "積極")

# later rounds (layer 2)
STYLE = {
    "保守": {"one": 10, "two": 12, "dbl": 13, "shift": 0, "sac_fit": 10, "sac_fav_fit": 10},
    "積極": {"one": 8, "two": 10, "dbl": 12, "shift": -1, "sac_fit": 10, "sac_fav_fit": 9},
}
# East's first action over 1M (decides which boards are opportunities)
FIRST = {
    "積極": {"one": 8, "two": 10, "weak": (5, 10), "dbl": 12},
    "保守": {"one": 10, "two": 12, "weak": (7, 10), "dbl": 13},
}
MI = {"S": 0, "H": 1}


def east_first_action(lens: list[int], hcp: int, m: int, style: str) -> str:
    """East's action directly over 1M by points and lengths; "" = pass.
    ``lens`` in S/H/D/C order, ``m`` the index of the opened major (S=0, H=1)."""
    t = FIRST[style]
    srt = sorted(lens, reverse=True)
    bal = srt[3] >= 2 and (srt[0] == 4 or (srt[0] == 5 and srt[1] == 3))
    if 15 <= hcp <= 18 and bal:
        return "1NT"
    if hcp >= 17:
        return "強牌"
    for s in range(4):
        if s == m or lens[s] < 5:
            continue
        one_level = (m == MI["H"] and s == MI["S"])
        if lens[s] >= 6 and t["weak"][0] <= hcp <= t["weak"][1]:
            return "弱跳"
        lo = t["one"] if one_level else (t["two"] if lens[s] == 5 else t["two"] - 2)
        if lo <= hcp <= 16:
            return "爭叫"
    others = [lens[s] for s in range(4) if s != m]
    if hcp >= t["dbl"] and lens[m] <= 2 and min(others) >= 3:
        return "加倍"
    return ""


def east_passes(east: Hand, major: str, style: str) -> bool:
    return not east_first_action(east.lengths(), east.hcp, MI[major], style)


def vul_adj(vul: str, style: str) -> int:
    """Point adjustment for East-West: unfavourable +2, both +1, none 0,
    favourable -1 (aggressive -2)."""
    we, they = vul in ("both", "EW"), vul in ("both", "NS")
    if we and not they:
        return 2
    if we and they:
        return 1
    if they and not we:
        return -2 if style == "積極" else -1
    return 0


def ew_first(pub: Public, me: Hand, style: str, balancing: bool) -> str:
    """First action by East-West (West direct, or either in balancing seat)."""
    t = STYLE[style]
    M = pub.M
    adj = vul_adj(pub.vul, style) + t["shift"] - (3 if balancing else 0)
    h = me.hcp
    lv_now = level(pub.auction.last_bid()[0])
    short = me.n(M) <= (1 if lv_now >= 4 else 2)
    if h >= t["dbl"] + adj and short and all(me.n(s) >= 3 for s in SUITS if s != M):
        return "X"
    opts = sorted((s for s in SUITS if s != M), key=lambda s: (-me.n(s), SUITS.index(s)))
    s = opts[0]
    L = me.n(s)
    eff = L + (1 if L >= 5 and me.n(opts[1]) >= 5 else 0)
    call = legal_cheapest(pub, s)
    if L < 5 or call is None:
        return "P"
    need = {
        1: [(5, t["one"])],
        2: [(5, t["two"]), (6, t["two"] - 2)],
        3: [(6, 9), (5, 13)],
        4: [(6, 11), (7, 8)],
        5: [(7, 10), (8, 7)],
    }.get(level(call), [])
    return call if any(eff >= k and h >= p + adj for k, p in need) else "P"


def decide(pub: Public, seat: str, me: Hand, style: str) -> tuple[str, str]:
    """(call, rule name) for East or West in layer 2."""
    a = pub.auction
    last = a.last_bid()
    pa = partner(seat)
    t = STYLE[style]
    M = pub.M
    if seat == "E" and len(a.calls) == 1:
        # boards come from the style's opportunity list, where East passes; a board
        # from elsewhere still gets a pass, but the trace shows it should have acted
        return "P", "east_first_pass" if east_passes(me, M, style) else "east_should_act"
    if last is None or same_side(seat, last[1]):
        return "P", "ours_highest"
    passes = 0
    for c in reversed(a.calls):
        if c != "P":
            break
        passes += 1
    balancing = passes == 2 and level(last[0]) <= 3
    if not pub.did(seat) and not pub.did(pa):
        if seat == "E" and not balancing:
            return "P", "east_passed_before"
        return ew_first(pub, me, style, balancing), "balance" if balancing else "first"
    if pub.did(pa, "takeout") and not pub.did(seat):
        return advance_takeout(pub, me, free=a.double_state() == 0), "advance"
    their = last[0]
    part_dt = 2.5 if pub.did(pa, "takeout") else 1.5 if pub.did(pa, "overcall") else 1.0
    if a.double_state() == 0 and me.defence(their[1]) + part_dt >= 8 - level(their) + 0.5:
        return "X", "penalty"
    best = None
    for s in SUITS:
        k = pub.shown.get(pa, {}).get(s, 0)
        if s != M and k and k + me.n(s) >= 8 and (best is None or k + me.n(s) > best[1]):
            best = (s, k + me.n(s))
    if best is None:
        return "P", "no_fit"
    s, fit = best
    call = legal_cheapest(pub, s)
    if call is None:
        return "P", "no_fit"
    va = vul_adj(pub.vul, style)
    if level(their) >= 4 and their[1] == M:
        need_fit = 11 if va == 2 else t["sac_fav_fit"] if va < 0 else t["sac_fit"]
        ok = fit >= need_fit and me.defence(M) <= 1.5 and level(call) <= 5
        return (call if ok else "P"), "sacrifice"
    adjlv = -1 if va == 2 else (1 if va < 0 and style == "積極" else 0)
    return (call if level(call) <= fit - 6 + adjlv else "P"), "law"


def advance_takeout(pub: Public, me: Hand, free: bool) -> str:
    M = pub.M
    if not free and me.n(M) >= 4 and me.defence(M) >= 1.5:
        return "P"
    opts = sorted((s for s in SUITS if s != M), key=lambda s: (-me.n(s), SUITS.index(s)))
    s = opts[0]
    call = legal_cheapest(pub, s)
    if call is None:
        return "P"
    if free and level(call) > me.n(s) + 3 - 6 and not (me.n(s) >= 5 and me.hcp >= 8 and level(call) <= 4):
        return "P"
    return call
