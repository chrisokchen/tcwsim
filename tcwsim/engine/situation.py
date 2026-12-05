"""Situation engine: North opens, North-South follow a bbDsl definition, East-West
follow versioned opponent rules (plan R1-5; ported from ccwLog/1203-1M4M-src).

Two modes
  legacy  reproduces the 12/03 and 12/04 studies: an illegal intention becomes a
          pass, and an auction cut at the call limit still returns its contract
  strict  for new research: an illegal intention, a chosen node with a condition
          bbDsl does not run, a pending force at the end, or the call limit, make
          the table unscorable with a reason (PRD CMN-09)
Both modes record the same trace and the same flags, so a replay in legacy mode can
also list which boards strict mode would have refused.

Peeking: a decision gets its own hand, a copy of the public state and its own
memory. ``next_call`` rebuilds a seat's decision after reshuffling the other hands
(tests/unit/test_situation_engine.py).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from tcwsim.bidding.auction import Auction, Contract, is_bid
from tcwsim.engine.hand import SUITS, Hand
from tcwsim.engine.public import Public, from_bb, legal_cheapest, level, observe, partner
from tcwsim.engine.system import DefinitionBidder
from tcwsim.opponents import after_1M
from tcwsim.report import records as R

CALL_LIMIT = 40
FORCING = {"one_round", "game"}
GAME = {"C": 5, "D": 5, "H": 4, "S": 4, "N": 3}


class Hooks(Protocol):
    """Optional study-specific rules (situation studies use them)."""

    def after_prefix(self, pub: Public) -> None: ...
    def before(self, pub: Public, seat: str, me: Hand, mem: dict) -> tuple[str, str] | None: ...
    def after(self, pub: Public, seat: str, me: Hand, mem: dict, call: str) -> str: ...


@dataclass
class Decision:
    call: str
    layer: str          # node | state | opponent | hook
    rule: str
    status: str = ""
    meaning: str = ""
    forcing: str = ""
    unchecked: tuple = ()


@dataclass
class BoardRun:
    calls: list[str]
    contract: Contract | None
    trace: list[R.CallTrace]
    state: str
    reason: str
    interfered: bool
    statuses: list[str]                   # node status of North-South calls (no interference)
    flags: list[str] = field(default_factory=list)  # what strict mode would refuse


# ------------------------------------------------------------- North-South contested
def ns_contested(pub: Public, seat: str, me: Hand, mem: dict, ns: DefinitionBidder) -> str:
    """North-South after East-West have entered (12/03 rules, §23 #22)."""
    a = pub.auction
    M = pub.M
    last = a.last_bid()
    their_last = last if last and last[1] in "EW" else None
    R_ = pub.R
    fit_known = me.n(M) + (4 if seat == "N" else 5)
    if seat == "S":
        if R_ == f"4{M}" or pub.did("S") or their_last is None:
            return "P"
        their = their_last[0]
        if a.double_state() == 0 and me.defence(their[1]) + 2.5 >= 8 - level(their) + 1:
            return "X"
        call = legal_cheapest(pub, M)
        if pub.did("N", "pass") and call and level(call) <= fit_known - 6:
            return call
        return "P"
    if "game" not in mem:
        if len(pub.ns_path) >= 3:
            mem["game"] = pub.ns_path[2] == f"4{M}"
        else:
            mem["game"] = ns.intent(me, pub.ns_path) == f"4{M}"
    if their_last is None:
        if mem.get("done"):
            return "P"
        mem["done"] = True
        if mem["game"] and a.legal(f"4{M}"):
            return f"4{M}"
        if R_ in ("3C", "3D") and a.legal(f"3{M}"):
            return f"3{M}"
        return "P"
    their = their_last[0]
    dt = me.defence(their[1])
    if R_ == f"4{M}":
        if mem.get("done"):
            return "P"
        mem["done"] = True
        if a.double_state() == 0 and dt >= 2:
            return "X"
        extra = me.n(M) >= 6 or sorted((me.n(s) for s in SUITS), reverse=True)[1] >= 5
        return f"5{M}" if extra and a.legal(f"5{M}") else "P"
    if mem["game"]:
        if a.legal(f"4{M}") and f"4{M}" not in a.calls:
            return f"4{M}"
        if a.double_state() == 0 and not mem.get("doubled"):
            mem["doubled"] = True
            return f"5{M}" if me.n(M) >= 7 and a.legal(f"5{M}") else "X"
        return "P"
    if a.double_state() == 0 and dt + 1.5 >= 8 - level(their) + 0.5:
        return "X"
    call = legal_cheapest(pub, M)
    return call if call and level(call) <= fit_known - 6 else "P"


# ------------------------------------------------------------------------ decisions
def decide(pub: Public, seat: str, me: Hand, mem: dict, ns: DefinitionBidder, layer: int,
           style: str) -> Decision:
    """One call from this seat's hand, a copy of the public state and its own memory."""
    view = pub.view()
    if seat in "NS":
        if not view.interfered:
            bid, info = ns.tree(me, view.ns_path)
            call = from_bb(bid)
            rule = "/".join(view.ns_path + [bid])
            if info is None:
                return Decision(call, "node", rule)
            return Decision(call, "node", rule, "" if info.status == "未標" else info.status,
                            info.desc, info.forcing or "", info.unchecked)
        return Decision(ns_contested(view, seat, me, mem, ns), "state", "ns_contested")
    if layer == 1 or not view.M:
        return Decision("P", "opponent", "layer1_pass" if layer == 1 else "no_1M")
    east_first = seat == "E" and len(view.auction.calls) == 1
    if not view.R and not east_first:
        return Decision("P", "opponent", "no_1M_raise")
    call, rule = after_1M.decide(view, seat, me, style)
    return Decision(call, "opponent", f"{after_1M.VERSION}/{style}/{rule}")


# ---------------------------------------------------------------------- one board
def bid_board(hands: dict[str, Hand], ns: DefinitionBidder, layer: int, vul: str = "none",
              style: str = "保守", *, mode: str = "legacy", prefix: list[str] | None = None,
              hooks: Any = None) -> BoardRun:
    if mode not in ("legacy", "strict"):
        raise ValueError(mode)
    a = Auction(dealer="N")
    pub = Public(a, vul)
    mem: dict[str, dict] = {s: {} for s in "NESW"}
    trace: list[R.CallTrace] = []
    statuses: list[str] = []
    flags: list[str] = []
    stop = ""
    force: tuple[str, str, str] | None = None   # (seat who owes a call, kind, set by)

    for c in prefix or []:
        seat = a.next_seat
        trace.append(R.CallTrace(seat=seat, call=c, intent=c, layer="prefix"))
        observe(pub, seat, c)
        a.add(c)
    if hooks is not None and prefix:
        hooks.after_prefix(pub)

    while not a.is_over():
        if len(a.calls) >= CALL_LIMIT:
            flags.append(R.CALL_LIMIT)
            stop = stop or R.CALL_LIMIT
            break
        seat = a.next_seat
        me = hands[seat]
        d = None
        if hooks is not None:
            hit = hooks.before(pub.view(), seat, me, mem[seat])
            if hit is not None:
                d = Decision(hit[0], "hook", hit[1])
        if d is None:
            d = decide(pub, seat, me, mem[seat], ns, layer, style)
        call = d.call
        if hooks is not None:
            new = hooks.after(pub.view(), seat, me, mem[seat], call)
            if new != call:
                d = Decision(new, "hook", f"after:{d.rule}")
                call = new
        intent = call
        legal = a.legal(call)
        disposition = "made"
        if d.unchecked:
            flags.append(R.UNSUPPORTED)
            if mode == "strict":
                stop = stop or R.UNSUPPORTED
        if not legal:
            flags.append(R.ILLEGAL)
            disposition = "coerced_pass"
            call = "P"
            if mode == "strict":
                stop = stop or R.ILLEGAL
                disposition = "stopped"
        # forcing: an uninterrupted pass by the player who owes a call
        if force and seat == force[0] and call == "P" and not pub.interfered:
            flags.append(R.FORCING_UNRESOLVED)
            if mode == "strict":
                stop = stop or R.FORCING_UNRESOLVED
        trace.append(R.CallTrace(
            seat=seat, call=call, intent=intent, legal=legal, disposition=disposition,
            layer=d.layer, rule_id=d.rule, status=d.status, meaning=d.meaning,
            forcing_before=force[1] if force else "", forcing_after=""))
        if stop and mode == "strict":
            break
        if d.status and call != "P" and d.layer == "node":
            statuses.append(d.status)
        observe(pub, seat, call, d.meaning)
        a.add(call)
        force = _update_force(force, seat, call, d, a)
        trace[-1].forcing_after = force[1] if force else ""

    if mode == "strict" and stop:
        return BoardRun(list(a.calls), None, trace, R.UNSCORABLE, stop, pub.interfered,
                        statuses, flags)
    contract = a.contract()
    return BoardRun(list(a.calls), contract, trace, R.DONE, "", pub.interfered, statuses, flags)


def _update_force(force, seat: str, call: str, d: Decision, a: Auction):
    """Track who owes a call after a forcing node (North-South, no interference)."""
    if d.layer == "node" and call != "P" and d.forcing in FORCING:
        return (partner(seat), d.forcing, seat)
    if force is None:
        return None
    owed, kind, _ = force
    if kind == "one_round" and seat == owed and call != "P":
        return None
    if kind == "game" and seat in "NS" and is_bid(call) and int(call[0]) >= GAME[call[1]]:
        return None
    if kind == "game" and seat in "NS" and call != "P":
        return (partner(seat), kind, seat)
    return force


def next_call(hands: dict[str, Hand], ns: DefinitionBidder, layer: int, vul: str, style: str,
              prefix: list[str]) -> str:
    """Replay ``prefix`` and return the next seat's call. The next seat re-decides its
    own earlier calls (rebuilding its memory); they must equal the prefix."""
    a = Auction(dealer="N")
    pub = Public(a, vul)
    mem: dict[str, dict] = {s: {} for s in "NESW"}
    target = a.seat_of(len(prefix))
    for c in prefix:
        seat = a.next_seat
        if seat == target:
            mine = decide(pub, seat, hands[seat], mem[seat], ns, layer, style).call
            if not a.legal(mine):
                mine = "P"
            if mine != c:
                return f"前段不符：{mine}≠{c}"
        observe(pub, seat, c)
        a.add(c)
    got = decide(pub, target, hands[target], mem[target], ns, layer, style).call
    return got if a.legal(got) else "P"


Reshuffle = Callable[[dict[str, Hand], str], dict[str, Hand]]
