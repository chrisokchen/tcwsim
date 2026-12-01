"""Phase-1 bidding engine: East opens 1NT; North-South defend with one of the eleven
methods; East-West continue with a fixed, method-independent 1NT system.

Layers (in this order for every call):
1. scripted logic: East-West 1NT system; the defenders' entry, the advancer's first
   response and the overcaller's answer (method specific, driven by ``Sem``);
2. the natural bidder, shared by all four players and all methods.

Every call returns a reason and (optionally) the information it shows, so auctions can
be reviewed and the shown information can be checked against the real hands.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from tcwsim.bidding.auction import Auction, bid_rank, cheapest, is_bid, partner, same_side
from tcwsim.hand.evaluate import SUITS, Hand, Shown
from tcwsim.systems.defenses import BY_CODE, Context, resolve
from tcwsim.systems.semantics import Sem, semantics

MAJORS = "SH"
GAME_PTS, MINOR_GAME_PTS, SLAM_PTS = 25, 28, 33


@dataclass
class Step:
    seat: str
    call: str
    by: str  # "script" or "natural"
    reason: str


@dataclass
class Board:
    hands: dict[str, Hand]
    defence: str
    weak_nt: bool = False
    ns_vul: bool = False
    ew_vul: bool = False
    passive_ew: bool = False  # test hook: East-West pass after 1NT (textbook examples)


@dataclass
class State:
    board: Board
    auction: Auction = field(default_factory=lambda: Auction("E"))
    shown: dict[str, Shown] = field(default_factory=lambda: {s: Shown() for s in "NESW"})
    steps: list[Step] = field(default_factory=list)
    over: str | None = None  # North-South player who entered
    entry: str | None = None  # the entry call
    entry_index: int | None = None
    sem: Sem | None = None
    illegal: list[str] = field(default_factory=list)
    inconsistent: list[str] = field(default_factory=list)
    forcing: list[int] = field(default_factory=list)  # indices of forcing calls
    status: str = "running"  # "complete" or "overlimit" when bid_board returns
    first_ns: int | None = None  # index of North-South's first non-pass call

    # -- helpers -------------------------------------------------------------
    def hand(self, seat: str) -> Hand:
        return self.board.hands[seat]

    def calls_after_entry(self) -> list[str]:
        return self.auction.calls[self.entry_index + 1 :] if self.entry_index is not None else []

    def nt_range(self) -> tuple[int, int]:
        return (12, 14) if self.board.weak_nt else (15, 17)

    def shift(self) -> int:
        """Responder point thresholds move up by 3 opposite a weak notrump."""
        return 3 if self.board.weak_nt else 0


Decision = tuple[str, str, dict | None]  # call, reason, shown-info kwargs


# =============================================================================
#  Shown-information helpers
# =============================================================================

def info(hcp: tuple[int, int] | None = None, **lengths: tuple[int, int]) -> dict:
    d: dict = dict(lengths)
    if hcp is not None:
        d["hcp"] = hcp
    return d


def forcing(data: dict | None = None) -> dict:
    """Mark a call as forcing: partner may not pass if the next opponent passes."""
    d = dict(data or {})
    d["forcing"] = True
    return d


def apply_info(state: State, seat: str, data: dict | None) -> None:
    if not data:
        return
    data = dict(data)
    if data.pop("forcing", False):
        state.forcing.append(len(state.auction.calls) - 1)
    if not data:
        return
    try:
        state.shown[seat] = state.shown[seat].narrow(**data)
    except ValueError as exc:
        state.inconsistent.append(f"{seat}: {exc}")


def partner_estimate(state: State, seat: str) -> float:
    """Expected HCP of partner: middle of the shown range, capped by what is left."""
    p = partner(seat)
    lo, hi = state.shown[p].hcp
    others = sum(state.shown[s].hcp[0] for s in "NESW" if s not in (seat, p))
    hi = min(hi, 40 - state.hand(seat).hcp - others)
    hi = max(hi, lo)
    return (lo + min(hi, lo + 12)) / 2


# =============================================================================
#  Natural bidder (shared)
# =============================================================================

def best_fit(state: State, seat: str) -> tuple[str | None, int]:
    h, p = state.hand(seat), state.shown[partner(seat)]
    best, best_key = None, (-1, -1, -1)
    for s in SUITS:
        total = h.length(s) + p.length[s][0]
        key = (1 if total >= 8 else 0, 1 if s in MAJORS else 0, total)
        if total >= 8 and key > best_key:
            best, best_key = s, key
    return best, (best_key[2] if best else 0)


def _last_call_of(state: State, seat: str) -> str | None:
    calls = state.auction.calls
    for i in range(len(calls) - 1, -1, -1):
        if state.auction.seat_of(i) == seat:
            return calls[i]
    return None


def _unshown_long_suit(state: State, seat: str, above: str) -> str | None:
    """A 6+ suit the side has not shown yet, biddable at the 2- or 3-level."""
    h, mine = state.hand(seat), state.shown[seat]
    for s in sorted(SUITS, key=lambda s: -h.length(s)):
        if h.length(s) >= 6 and mine.length[s][0] < 6 and h.hcp >= 6:
            call = cheapest(s, above)
            if call and int(call[0]) <= 3:
                return call
    return None


def natural(state: State, seat: str) -> Decision:
    h = state.hand(seat)
    pts = h.hcp + partner_estimate(state, seat)
    fit, fit_len = best_fit(state, seat)
    last = state.auction.last_bid()
    ours = last is not None and same_side(last[1], seat)

    target: str | None = None
    if fit:
        if pts >= SLAM_PTS:
            target = f"6{fit}"
        elif fit in MAJORS and pts >= GAME_PTS:
            target = f"4{fit}"
        elif fit not in MAJORS and pts >= MINOR_GAME_PTS:
            target = f"5{fit}"
        elif fit not in MAJORS and pts >= GAME_PTS and h.is_balanced:
            target = "3N"
        else:
            target = f"{max(1, min(fit_len - 6, 4))}{fit}"  # LoTT
    elif pts >= GAME_PTS:
        target = "3N"

    game_pts = MINOR_GAME_PTS if fit and fit not in MAJORS and target != "3N" else GAME_PTS
    is_game = target is not None and pts >= game_pts and (
        target == "3N" or (target[1] in MAJORS and int(target[0]) >= 4)
        or int(target[0]) >= 5)
    if ours:
        if state.auction.double_state() == 2:
            return "P", "自然：己方已再加倍", None
        if is_game and bid_rank(target) > bid_rank(last[0]):
            return target, f"自然：成局 {target}（聯手估 {pts:.0f} 點，配合 {fit_len} 張）", None
        return "P", "自然：不再加叫（無競叫時不依 LoTT 加叫）", None

    if last is None:
        return "P", "自然：無行動", None
    p_last = _last_call_of(state, partner(seat))
    if p_last == "X" and state.auction.double_state() == 1:
        return "P", "自然：尊重同伴的加倍", None
    own = _unshown_long_suit(state, seat, last[0])
    if own and not fit:
        return own, f"自然：報出未顯示的長套 {own[1]}", info(**{own[1]: (6, 13)})
    # opponents hold the contract
    if target and bid_rank(target) > bid_rank(last[0]):
        need = cheapest(target[1], last[0])
        if need and bid_rank(need) <= bid_rank(target):
            call = target if int(target[0]) >= 3 and pts >= GAME_PTS else need
            return call, f"自然：競叫 {call}（聯手估 {pts:.0f} 點，配合 {fit_len} 張）", None
    strain = last[0][1]
    trumps = h.length(strain) if strain != "N" else 0
    level = int(last[0][0])
    penalty = (strain == "N" and pts >= 22 and h.hcp >= 10) or (
        strain != "N" and ((level == 2 and trumps >= 4 and pts >= 22)
                           or (level >= 3 and trumps >= 3 and pts >= 21)))
    if state.auction.legal("X", seat) and level >= 2 and penalty:
        return "X", f"自然：罰倍（聯手估 {pts:.0f} 點、王牌 {trumps} 張）", None
    return "P", "自然：不競叫", None


# =============================================================================
#  East-West: a fixed 1NT system (identical for every defence)
# =============================================================================

def east_west(state: State, seat: str) -> Decision | None:
    calls = state.auction.calls
    h = state.hand(seat)
    lo, hi = state.nt_range()
    sh = state.shift()
    if seat == "E" and not calls:
        return "1N", "1NT 開叫", info((lo, hi), S=(2, 5), H=(2, 5), D=(2, 5), C=(2, 5))

    # "systems on": South passed, or made an artificial (non-penalty) double;
    # every later North-South call is a pass.
    def quiet(n: int) -> bool:
        first_ok = calls[1] == "P" or (calls[1] == "X" and state.sem is not None
                                       and state.sem.kind != "pen")
        return len(calls) == n and first_ok and all(c == "P" for c in calls[3:n:2])

    if seat == "W" and len(calls) == 2 and quiet(2) and calls[1] == "P":
        return west_uncontested(h, sh)
    if seat == "E" and quiet(4) and calls[2] != "P":
        return east_rebid(state, calls[2])
    if seat == "W" and quiet(6):
        return west_second(state, calls[2], calls[4])
    if seat == "E" and quiet(8):
        return east_third(state, calls[2], calls[4], calls[6])

    # interference by South: 1N (S) ?
    if seat == "W" and len(calls) == 2 and calls[1] != "P":
        return west_after_interference(state, h, sh)
    # interference after West's response is handled naturally; East answers West's
    # 3-level new suit, which is forcing by agreement whatever West holds (no peeking)
    if seat == "E" and len(calls) == 4 and state.over == "S" and is_bid(calls[1]) \
            and calls[2] in ("3H", "3S") and calls[3] in ("P", "X"):
        m = calls[2][1]
        return (f"4{m}", f"3{m} 迫叫（約定）：有三張支持", None) if h.length(m) >= 3 else \
            ("3N", f"3{m} 迫叫（約定）：無三張支持", None)
    return None


def west_uncontested(h: Hand, sh: int) -> Decision:
    hcp = h.hcp
    if h.length("S") >= 5 or h.length("H") >= 5:
        m = "S" if h.length("S") >= h.length("H") else "H"
        return ("2H" if m == "S" else "2D"), f"轉換：5+{m}", info(**{m: (5, 13)})
    if hcp >= 8 + sh and (h.length("S") >= 4 or h.length("H") >= 4):
        return "2C", "Stayman：有四張高花，邀請以上", info((8 + sh, 40))
    if hcp <= 7 + sh:
        return "P", "弱，無高花", info((0, 7 + sh))
    if hcp <= 9 + sh:
        return "2N", "邀請", info((8 + sh, 9 + sh))
    if hcp <= 15 + sh:
        return "3N", "成局", info((10 + sh, 15 + sh))
    if hcp <= 17 + sh:
        return "4N", "量化邀請", info((16 + sh, 17 + sh))
    return "6N", "小滿貫", info((18 + sh, 40))


def east_rebid(state: State, w: str) -> Decision:
    h = state.hand("E")
    hi = state.nt_range()[1]
    if w == "2D":
        return "2H", "完成轉換", None
    if w == "2H":
        return "2S", "完成轉換", None
    if w == "2C":
        if h.length("H") >= 4:
            return "2H", "Stayman：四張 ♥", info(H=(4, 5))
        if h.length("S") >= 4:
            return "2S", "Stayman：四張 ♠", info(S=(4, 5), H=(2, 3))
        return "2D", "Stayman：無四張高花", info(S=(2, 3), H=(2, 3))
    if w == "2N":
        return ("3N", "接受邀請", None) if h.hcp >= hi - 1 else ("P", "拒絕邀請", None)
    if w == "4N":
        return ("6N", "接受量化", None) if h.hcp >= hi - 1 else ("P", "拒絕量化", None)
    return "P", "答叫者已定約", None


def west_second(state: State, w1: str, e1: str) -> Decision:
    h = state.hand("W")
    sh = state.shift()
    hcp = h.hcp
    if w1 in ("2D", "2H"):
        m = "H" if w1 == "2D" else "S"
        if hcp <= 7 + sh:
            return "P", "轉換後弱牌停叫", info((0, 7 + sh))
        if hcp <= 9 + sh:
            return (f"3{m}", "六張邀請", info((8 + sh, 9 + sh))) if h.length(m) >= 6 else \
                ("2N", "五張邀請", info((8 + sh, 9 + sh)))
        if hcp >= 16 + sh:
            return (f"6{m}", "六張，滿貫", info((16 + sh, 40))) if h.length(m) >= 6 else \
                ("4N", "五張，量化滿貫邀請", info((16 + sh, 40)))
        return (f"4{m}", "六張成局", info((10 + sh, 15 + sh))) if h.length(m) >= 6 else \
            ("3N", "五張成局，請選擇", info((10 + sh, 15 + sh)))
    if w1 == "2C":
        fit = e1[1] if e1 in ("2H", "2S") and h.length(e1[1]) >= 4 else None
        if hcp >= 16 + sh:
            return (f"6{fit}", "Stayman 配合，滿貫", None) if fit else                 ("4N", "Stayman 無配合，量化", info((16 + sh, 40)))
        if fit:
            return (f"3{fit}", "Stayman 配合邀請", None) if hcp <= 9 + sh else \
                (f"4{fit}", "Stayman 配合成局", None)
        return ("2N", "Stayman 無配合邀請", None) if hcp <= 9 + sh else \
            ("3N", "Stayman 無配合成局", None)
    return "P", "已定約", None


def east_third(state: State, w1: str, e1: str, w2: str) -> Decision:
    h = state.hand("E")
    hi = state.nt_range()[1]
    maxi = h.hcp >= hi - 1
    if w1 in ("2D", "2H"):
        m = "H" if w1 == "2D" else "S"
        if w2 == "2N":
            if h.length(m) >= 3:
                return (f"4{m}", "邀請：高限有支持", None) if maxi else (f"3{m}", "低限有支持", None)
            return ("3N", "邀請：高限無支持", None) if maxi else ("P", "低限無支持", None)
        if w2 == "3N":
            return (f"4{m}", "選擇高花成局", None) if h.length(m) >= 3 else ("P", "選擇 3NT", None)
        if w2 == f"3{m}":
            return (f"4{m}", "接受邀請", None) if maxi else ("P", "拒絕邀請", None)
        if w2 == "4N":
            if h.length(m) >= 3:
                return (f"6{m}", "接受量化：有支持", None) if maxi else (f"5{m}", "拒絕：有支持", None)
            return ("6N", "接受量化", None) if maxi else ("P", "拒絕量化", None)
    if w1 == "2C" and w2 in ("3H", "3S"):
        return (f"4{w2[1]}", "接受邀請", None) if maxi else ("P", "拒絕邀請", None)
    if w1 == "2C" and w2 == "2N":
        return ("3N", "接受邀請", None) if maxi else ("P", "拒絕邀請", None)
    if w1 == "2C" and w2 == "4N":
        return ("6N", "接受量化", None) if maxi else ("P", "拒絕量化", None)
    return "P", "已定約", None


def west_after_interference(state: State, h: Hand, sh: int) -> Decision:
    sem = state.sem
    entry = state.entry
    hcp = h.hcp
    # suits the entry promises; Suction shows one suit OR two others, so none is certain
    their = set(sem.known) if sem and sem.kind not in ("suction", "suction2") else set()
    if entry == "X" and sem and sem.kind == "pen":
        long5 = [s for s in SUITS if h.length(s) >= 5]
        if hcp <= 6 + sh and long5:
            s = max(long5, key=h.length)
            return f"2{s}", "對方罰倍：弱牌逃叫", info((0, 6 + sh), **{s: (5, 13)})
        if hcp >= 8 + sh:
            return "XX", "對方罰倍：我方牌力過半", info((8 + sh, 40))
        return "P", "對方罰倍：無明確行動", None
    if entry == "X":  # artificial double: systems on
        return west_uncontested(h, sh)
    # a bid by South
    strain = entry[1]
    game = hcp >= 10 + sh
    unbid_major5 = [m for m in MAJORS if h.length(m) >= 5 and m not in their]
    if state.auction.legal("X", "W") and hcp >= 8 + sh and (
        (strain in their and h.length(strain) >= 4) or (strain not in their and strain != "N"
                                                         and h.length(strain) >= 5)
    ):
        return "X", "罰倍取向：對方叫品花色有長度", info((8 + sh, 40))
    if game:
        if unbid_major5:
            m = unbid_major5[0]
            call = cheapest(m, entry)
            if call and int(call[0]) <= 3:
                return f"3{m}", "成局牌：五張高花迫叫", forcing(info((10 + sh, 40), **{m: (5, 13)}))
        return "3N", "成局牌：直接 3NT", info((10 + sh, 40))
    # Public agreement (audit 2026-11-29 §2.2): after South's bid, a new suit at the
    # 2-level is competitive (NF); any new suit at the 3-level is forcing (10+).
    # Weak hands therefore never bid at the 3-level, so East needs no hidden information.
    for s in sorted(SUITS, key=lambda s: -h.length(s)):
        if s in their or h.length(s) < 5:
            continue
        call = cheapest(s, entry)
        if call and int(call[0]) == 2:
            return call, "競叫：自然長套，不迫叫", info(**{s: (5, 13)})
    return "P", "被干擾：無適當叫品", None


# =============================================================================
#  North-South: entry and scripted continuations
# =============================================================================

def ctx_for(state: State, seat: str) -> Context:
    calls = state.auction.calls
    return Context(vulnerable=state.board.ns_vul, balancing=(seat == "N" and calls == ["1N", "P", "P"]),
                   weak_nt=state.board.weak_nt)


def sem_info(sem: Sem, hcp_lo: int) -> dict:
    if sem.kind in ("suction", "suction2"):  # one-suiter OR two-suiter: no length promise
        return info((hcp_lo, 40))
    lengths = {s: (sem.min_len, 13) for s in sem.known}
    return info((hcp_lo, 40), **lengths)


def north_south(state: State, seat: str) -> Decision | None:
    calls = state.auction.calls
    defence = BY_CODE[resolve(state.board.defence, state.board.weak_nt)]
    h = state.hand(seat)
    if state.over is None:
        direct = seat == "S" and calls == ["1N"]
        balancing = seat == "N" and calls == ["1N", "P", "P"]
        if direct or balancing:
            ctx = ctx_for(state, seat)
            call = defence.choose(h, ctx)
            if call == "P":
                return "P", "不進場", None
            state.over, state.entry, state.entry_index = seat, call, len(calls)
            state.sem = semantics(defence.code, call)
            lo = 15 if state.sem.kind == "pen" else 5  # lowest shared threshold (§16.2.2)
            return call, f"進場：{_meaning(defence, call)}", sem_info(state.sem, lo)
        return None
    after = state.calls_after_entry()
    adv = partner(state.over)
    ladder = _tcw(state) and state.sem.relay == "ladder"
    # advancer's first call: opponents passed (or doubled) in between
    if seat == adv and len(after) == 1 and after[0] in ("P", "X", "XX"):
        return advancer_first(state, seat, after[0])
    # TCW §16.2.3 "(1NT)-X-(their bid)-?": the ladder continues in competition
    if ladder and seat == adv and len(after) == 1 and is_bid(after[0]):
        return tcw_ladder_contested(state, seat, after[0])
    # overcaller's answer to a scripted advancer call
    if seat == state.over and len(after) == 3 and after[0] in ("P", "X", "XX") \
            and after[2] in ("P", "X"):
        return overcaller_answer(state, seat, after[1])
    if ladder and seat == state.over and len(after) == 3 and is_bid(after[0]) \
            and after[2] == "P":
        return tcw_contested_answer(state, seat, after[0], after[1])
    # advancer's second call after the answer to a relay / ask
    if seat == adv and len(after) == 5 and after[2] in ("P", "X") and after[4] in ("P", "X"):
        return advancer_second(state, seat, after[1], after[3])
    return None


def _meaning(defence, call: str) -> str:
    for r in defence.rules:
        if r.call == call:
            return r.meaning
    return call


def _tcw(state: State) -> bool:
    return state.board.defence.startswith("TCW")


def advancer_first(state: State, seat: str, opp: str) -> Decision:
    sem, h = state.sem, state.hand(seat)
    entry = state.auction.last_bid()[0]  # last real bid (an entry X is not a bid)
    weak_nt = state.board.weak_nt
    kind = sem.kind
    pts_partner = 9 if kind != "pen" else 15
    est = h.hcp + pts_partner
    if kind == "pen":
        if opp == "P":
            long5 = [s for s in SUITS if h.length(s) >= 5]
            if h.hcp <= 4 and long5:
                s = max(long5, key=h.length)
                return f"2{s}", "同伴罰倍：極弱長套逃叫", info((0, 4))
            return "P", "同伴罰倍：留罰", None
        if opp == "XX" and h.hcp <= 6:
            four = [s for s in SUITS if h.length(s) >= 4]
            if four:
                s = max(four, key=h.length)
                return f"2{s}", "對方再加倍：弱牌逃叫", info((0, 6))
        return None  # opponents acted: natural
    if kind == "minors":
        s = "C" if h.length("C") >= h.length("D") else "D"
        return f"3{s}", "雙低：選較長低花", None
    if kind in ("anchor", "unknown") and sem.relay != "ladder":
        own = [s for s in SUITS if h.length(s) >= 7 or (h.length(s) >= 6 and h.hcp >= 11)]
        if own and not (kind == "anchor" and h.length(sem.known[0]) >= 3):
            s = max(own, key=h.length)
            call = cheapest(s, entry)
            if call and int(call[0]) <= 3:
                return call, f"不接力：自己的長套 {s}", info(**{s: (6, 13)})
    if kind == "nat":
        return None  # natural bidder raises / passes
    if kind == "two":
        return advance_two(state, seat, sem, entry, h, est)
    if kind == "anchor":
        if sem.relay == "ladder":
            return tcw_ladder(state, seat, h, weak_nt)
        a = sem.known[0]
        if h.length(a) >= 3:
            if est >= GAME_PTS and a in MAJORS:
                return f"4{a}", f"支持錨定花色 {a}：成局", info((12, 40), **{a: (3, 13)})
            if a == entry[1]:
                return "P", f"支持錨定花色 {a}：就打同伴的叫品", info(**{a: (3, 13)})
            return cheapest(a, entry), f"支持錨定花色 {a}", info(**{a: (3, 13)})
        relay = "2N" if sem.relay == "2N" else _step(entry)
        # Would the overcaller answer at the three level in a suit we cannot stand?
        need = 2 if sem.relay == "2N" and a == "S" and entry == "2S" and \
            state.board.defence == "RIP" else 3  # Ripcord 2♠ promises a six-card minor
        risky = [s for s in sem.options if s != relay[1]
                 and int(cheapest(s, relay)[0]) >= 3 and h.length(s) < need]
        if risky and h.hcp < 10 and h.length(a) >= 2:
            if a == entry[1]:
                return "P", f"不接力：第二門可能在三線且無容忍度，就打 {a}", None
            return cheapest(a, entry), f"不接力：改叫錨定花色 {a}", None
        if sem.relay == "2N":
            return "2N", "接力：請報第二門", forcing()
        return relay, "接力：P/C", None
    if kind == "unknown":
        return sem.relay, "接力：請報出單套（P/C）", info((0, 40))
    if kind == "transfer":
        s = sem.known[0]
        return cheapest(s, entry), f"完成轉換到 {s}", None
    if kind == "rip2c":
        return "2D", "接受 ♦（P/C）", None
    if kind == "suction":
        s = sem.known[0]
        return cheapest(s, entry), f"假設單套 {s}（P/C）", None
    if kind == "suction2":
        return "3C", "假設 ♣+♥（P/C）", None
    return None


def _step(entry: str) -> str:
    strains = "CDHSN"
    level, s = int(entry[0]), entry[1]
    nxt = strains.index(s) + 1
    if nxt == 5:
        return f"{level + 1}C"
    return f"{level}{strains[nxt]}"


def advance_two(state: State, seat: str, sem: Sem, entry: str, h: Hand, est: float) -> Decision:
    a, b = sem.known
    la, lb = h.length(a), h.length(b)
    if la == lb:
        choice = a if a in MAJORS and b not in MAJORS else (b if b in MAJORS and a not in MAJORS
                                                           else max(a, b, key="CDHS".index))
        if _tcw(state):
            choice = "H" if "H" in (a, b) else choice
    else:
        choice = a if la > lb else b
    # TCW 2♣ (♣+♥): 2-2 -> 2♦ asks for the longer suit
    if _tcw(state) and entry == "2C" and la == lb and la <= 2:
        return "2D", "問較長的一門", forcing(info((0, 40)))
    n = h.length(choice)
    if est >= GAME_PTS and choice in MAJORS and n >= 3:
        return f"4{choice}", f"成局：{choice}", info((12, 40), **{choice: (3, 13)})
    if _tcw(state) and h.hcp >= (11 if state.board.weak_nt else 12) and n >= 3:
        return "2N", "問叫：邀請以上", forcing(info((11, 40)))
    # Three intents, decided before any level is computed (audit 2026-11-29 §2.3):
    # preference (lowest call, pass if it is partner's suit), pre-emptive raise.
    if _tcw(state):  # TCW §16.2.4: every direct raise is pre-emptive with 4+ support
        raise_level = 3 if n >= 4 else 0
    else:  # other methods: law of total tricks with the promised length
        raise_level = min(n + sem.min_len - 6, 3) if n >= 4 else 0
    low = int(entry[0]) if choice == entry[1] else int(cheapest(choice, entry)[0])
    level = max(low, raise_level)
    if choice == entry[1] and level == int(entry[0]):
        return "P", f"偏好 {choice}（同伴已叫，{n} 張）", None
    call = f"{level}{choice}"
    if level > low:
        return call, f"阻擊性加叫 {choice}（{n} 張）", info(**{choice: (4, 13)})
    return call, f"偏好 {choice}（{n} 張）", None


def tcw_ladder(state: State, seat: str, h: Hand, weak_nt: bool) -> Decision:
    """TCW §16.2.3: advancer after (1NT)-X-(P)."""
    s, hh, d, c = (h.length(x) for x in "SHDC")
    pen_min = 10 if weak_nt else 12
    if h.hcp >= pen_min and (h.is_balanced or h.is_semi_balanced) and s <= 3:
        return "P", "罰放", info((pen_min, 40))
    if s >= 4:
        if h.hcp >= 11:
            return "2N", "問叫：♠ 配合，邀請以上", forcing(info((11, 40), S=(3, 13)))
        if s >= 5 and h.hcp <= 7:
            return "3S", "阻擊加叫", info((0, 7), S=(5, 13))
        return "2S", "要打 2♠", info(S=(3, 13))
    if s == 3:
        if hh >= 4:
            return "2H", "P/C：♥4、♠3", info(H=(4, 13), S=(3, 3))
        return "2S", "要打 2♠（三張）", info(S=(3, 3))
    if s == 2:
        if min(hh, d, c) >= 3:
            return "2C", "P/C：三門皆可", None
        if c <= 2:
            return "2D", "P/C：不要 ♣", None
        return "2S", "要打 2♠（兩張，其他門更差）", None
    return ("2C", "P/C：♠ 短", None) if c >= 3 else ("2D", "P/C：♠ 短、不要 ♣", None)


def tcw_ladder_contested(state: State, seat: str, theirs: str) -> Decision:
    """TCW §16.2.3, (1NT)-X-(bid)-?. Up to 2♥ (artificial, or a natural escape):
    X = ask for the second suit (replaces the 2♣ relay), 2♠ = compete, 2NT = ask,
    3♠ = pre-empt. Over 2♠ or higher: X = penalty-oriented; 3-level new suit NF."""
    h = state.hand(seat)
    s = h.length("S")
    low = bid_rank(theirs) < bid_rank("2S")
    if low:
        if s >= 4 and h.hcp >= 11:
            return "2N", "競叫中問叫：♠ 配合，邀請以上", forcing(info((11, 40), S=(4, 13)))
        if s >= 5 and h.hcp <= 7:
            return "3S", "競叫中阻擊加叫", info((0, 7), S=(5, 13))
        if s >= 3:
            return "2S", "競叫：要打 ♠", info(S=(3, 13))
        if h.hcp >= 6 and state.auction.legal("X", seat):
            return "X", "取代接力：請叫第二門", None
        return "P", "對方叫牌後：無行動", None
    strain = theirs[1]
    if strain != "N" and h.length(strain) >= 4 and h.hcp >= 8 and state.auction.legal("X", seat):
        return "X", "罰倍取向", None
    if strain == "N" and h.hcp >= 8 and state.auction.legal("X", seat):
        return "X", "罰倍取向（對方叫 NT）", None
    own = [x for x in "HDC" if h.length(x) >= 6]
    if own:
        call = cheapest(own[0], theirs)
        if call and int(call[0]) == 3:
            return call, "三線新花：自然，不迫叫", info(**{own[0]: (6, 13)})
    if s >= 4 and bid_rank(theirs) < bid_rank("3S") and h.hcp >= 6:
        return "3S", "♠ 配合競叫", info(S=(4, 13))
    return "P", "對方叫牌後：無行動", None


def tcw_contested_answer(state: State, seat: str, theirs: str, adv: str) -> Decision | None:
    """The doubler's answer when partner continued the ladder over their bid."""
    h = state.hand(seat)
    if adv == "2N":
        return tcw_answer(state, seat, "2N")
    if adv != "X":
        return None
    s2 = second_suit(h, "S", ("H", "D", "C"))
    if s2 == theirs[1]:
        return "P", f"第二門正是對方叫的 {s2}：罰放", None
    call = cheapest(s2, theirs)
    return call, f"報第二門 {s2}", info(**{s2: (4, 13)})


def second_suit(h: Hand, anchor: str, options: tuple[str, ...]) -> str:
    """Overcaller's second suit (longest of options with 4+; ties -> higher rank)."""
    cands = [s for s in options if h.length(s) >= 4]
    return max(cands, key=lambda s: (h.length(s), "CDHS".index(s))) if cands else anchor


def overcaller_answer(state: State, seat: str, adv_call: str) -> Decision | None:
    sem, h, entry = state.sem, state.hand(seat), state.entry
    if adv_call in ("P", "X", "XX"):
        return None
    if sem.kind == "anchor" and sem.relay == "ladder":
        return tcw_answer(state, seat, adv_call)
    if sem.kind == "anchor" and adv_call == "2N":
        s2 = second_suit(h, sem.known[0], sem.options)
        return f"3{s2}", f"報第二門 {s2}", info(**{s2: (4, 13)})
    if sem.kind == "anchor" and adv_call == _step(entry):
        s2 = second_suit(h, sem.known[0], sem.options)
        if s2 == adv_call[1]:
            return "P", "第二門正是接力花色", None
        return cheapest(s2, adv_call), f"改正到第二門 {s2}", info(**{s2: (4, 13)})
    if sem.kind == "unknown" and adv_call == sem.relay:
        suit = max(sem.options, key=lambda s: (h.length(s), "CDHS".index(s)))
        if suit == adv_call[1]:
            return "P", "單套正是接力花色", None
        return cheapest(suit, adv_call), f"報出單套 {suit}", info(**{suit: (6, 13)})
    if sem.kind == "rip2c" and adv_call == "2D":
        if h.length("D") >= 5 and not (h.length("S") >= 4 and h.length("H") >= 4):
            return "P", "♦ 單套", None
        return "2H", "雙高（P/C）", info(S=(4, 13), H=(4, 13))
    if sem.kind == "suction":
        if h.length(sem.known[0]) >= 6:
            return "P", "單套", None
        low = min(sem.options, key="CDHS".index)
        return cheapest(low, adv_call), f"雙套：先叫較低的 {low}", info(
            **{s: (4, 13) for s in sem.options})
    if sem.kind == "suction2" and adv_call == "3C":
        if h.length("C") >= 4 and h.length("H") >= 4:
            return "P", "♣+♥", None
        return "3D", "♦+♠", info(D=(4, 13), S=(4, 13))
    if sem.kind == "two" and _tcw(state) and adv_call == "2D" and entry == "2C":
        return ("2H", "♥ 較長或等長", None) if h.length("H") >= h.length("C") else \
            ("3C", "♣ 較長", None)
    if sem.kind == "two" and _tcw(state) and adv_call == "2N":
        return tcw_two_ask_answer(state, h, entry)
    return None


def tcw_answer(state: State, seat: str, adv: str) -> Decision | None:
    """TCW §16.2.3: the doubler's answer to the ladder."""
    h = state.hand(seat)
    s2 = second_suit(h, "S", ("H", "D", "C"))
    six_spades = h.length("S") >= 6
    if adv == "2C":
        if six_spades and s2 != "H":
            return "2S", "6♠ 加四張旁門", None
        return ("P", "第二門是 ♣", None) if s2 == "C" else (cheapest(s2, "2C"), f"第二門 {s2}", None)
    if adv == "2D":
        if s2 == "D":
            return "P", "第二門是 ♦", None
        if s2 == "H":
            return "2H", "第二門 ♥", None
        return ("2S", "第二門 ♣，♠5", None) if h.length("S") >= 5 else ("3C", "第二門 ♣，♠4", None)
    if adv == "2H":
        if s2 == "H":
            return "P", "有 ♥", None
        if h.length("S") == 4 and h.length(s2) >= 6:
            return f"3{s2}", "♠4 加六張低花", None
        return "2S", "沒有 ♥，回 ♠", None
    if adv == "2S":
        hi = 15
        return ("3S", "額外實力：邀請", None) if h.hcp >= hi else ("P", "低限", None)
    if adv == "2N":
        return ("3S", "♠6+", None) if six_spades else (f"3{s2}", f"第二門 {s2}", None)
    if adv == "3S":
        return "P", "同伴阻擊", None
    return None


def tcw_two_ask_answer(state: State, h: Hand, entry: str) -> Decision:
    minor = entry[1]
    other = "D" if minor == "C" else "C"
    high = h.hcp >= (12 if not state.board.weak_nt else 11)
    lm, lh = h.length(minor), h.length("H")
    # TCW §16.2.4: own real suit = minimum (may be passed); the other two = maximum,
    # forcing to game or four of a minor. ``ask_answers`` decodes with the same table.
    if state.board.defence == "TCW-B":  # A15: classify by relative length first
        if not high:
            return (f"3{minor}", "低限，低花較長", None) if lm > lh else ("3H", "低限，♥ 較長或等長", None)
        if lm > lh:
            return f"3{other}", "高限，低花較長（人工）", forcing()
        return ("3S", "高限，♥ 較長（人工）", forcing()) if lh > lm else ("3N", "高限，等長", None)
    # TCW-A: v1.1 table; "5-5" read as both suits 5+ (6-5 included, see audit reply)
    if not high:
        return ("3H", "低限，♥5+", None) if lh >= 5 else (f"3{minor}", "低限，低花較長", None)
    if lm >= 5 and lh >= 5:
        return "3N", "高限 5-5", None
    return ("3S", "高限，♥5+（人工）", forcing()) if lh >= 5 else \
        (f"3{other}", "高限，低花較長（人工）", forcing())


def ask_answers(entry: str) -> dict[str, str]:
    """Public meaning of the overcaller's answers to TCW 2♣/2♦ – 2NT (one shared table)."""
    minor = entry[1]
    other = "D" if minor == "C" else "C"
    return {f"3{minor}": "low-minor", "3H": "low-heart", f"3{other}": "high-minor",
            "3S": "high-heart", "3N": "high-55"}


def advancer_second(state: State, seat: str, adv1: str, ans: str) -> Decision | None:
    """After an ask / relay was answered: choose the contract (pass if it is reached)."""
    d = _advancer_second(state, seat, adv1, ans)
    if d is not None and d[0] != "P" and is_bid(ans) and bid_rank(d[0]) <= bid_rank(ans):
        return "P", f"{d[1]}（已是同伴的回答）", None
    return d


def _advancer_second(state: State, seat: str, adv1: str, ans: str) -> Decision | None:
    h = state.hand(seat)
    if adv1 != "2N":
        return None  # P/C sequences: natural bidder decides
    est = h.hcp + (13 if ans in ("3N",) else 11)
    sem = state.sem
    if sem.kind == "anchor" and _tcw(state):
        if ans == "3S" or h.length("S") >= 4:
            return ("4S", "♠ 配合成局", None) if est >= GAME_PTS else ("3S", "♠ 配合停", None)
        s2 = ans[1]
        if h.length(s2) >= 4 and s2 in MAJORS:
            return ("4H", "♥ 配合成局", None) if est >= GAME_PTS else ("P", "♥ 配合停", None)
        return ("3N", "無高花配合，成局", None) if est >= GAME_PTS else ("P", "停在三線", None)
    if sem.kind == "two" and _tcw(state):
        meaning = ask_answers(state.entry).get(ans)
        minor = state.entry[1]
        if meaning in ("low-minor", "low-heart") and est < GAME_PTS + 2:
            return "P", "低限：停", None
        if meaning == "high-minor":  # minor longer, hearts may be only four
            if h.length("H") >= 4:
                return "4H", "高限低花較長：♥ 四張配合成局", None
            if h.length(minor) >= 3 and not h.is_balanced:
                return (f"5{minor}", "高限低花較長：低花成局", None) if est >= MINOR_GAME_PTS \
                    else (f"4{minor}", "高限低花較長：停四線低花", None)
            return "3N", "高限低花較長：3NT", None
        if h.length("H") >= 3:
            return "4H", "♥ 成局", None
        return "3N", "成局", None
    return None


# =============================================================================
#  Driver
# =============================================================================

def decide(state: State, seat: str) -> tuple[Decision, str]:
    if state.board.passive_ew and seat in "EW" and state.auction.calls:
        return ("P", "測試：東西家不干擾", None), "script"
    scripted = east_west(state, seat) if seat in "EW" else north_south(state, seat)
    if scripted is not None:
        return scripted, "script"
    return natural(state, seat), "natural"


def consistency_violations(state: State) -> list[str]:
    """Shown information that the real hands contradict (M7 core check)."""
    out = []
    for seat in "NESW":
        for v in state.shown[seat].consistent_with(state.hand(seat)):
            out.append(f"{seat}: {v}")
    return out


def bid_board(board: Board, max_calls: int = 40) -> State:
    state = State(board)
    while not state.auction.is_over() and len(state.auction.calls) < max_calls:
        seat = state.auction.next_seat
        (call, reason, shown), by = decide(state, seat)
        if not state.auction.legal(call, seat):
            state.illegal.append(f"{seat} {call}（{reason}）於 {' '.join(state.auction.calls)}")
            call, reason, shown, by = "P", f"非法叫品改 P：{reason}", None, "fallback"
        state.auction.add(call)
        apply_info(state, seat, shown)
        state.steps.append(Step(seat, call, by, reason))
        if seat in "NS" and call != "P" and state.first_ns is None:
            state.first_ns = len(state.auction.calls) - 1
    state.status = "complete" if state.auction.is_over() else "overlimit"
    return state
