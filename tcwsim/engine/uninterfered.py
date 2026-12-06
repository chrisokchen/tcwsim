"""Uninterfered auctions (plan R2-2, R2-4, R2-5; PRD AUC-01–04, CMN-09).

One side bids from its bbDsl definition; the other side passes throughout. Any
dealer, any vulnerability. The passes before the opening count: they decide the
opening seat and whether the responder is a passed hand, and bbDsl applies the
definition's seat, passed-hand and vulnerability overrides for that (B1, B2).

Each call of the bidding side goes through three layers:

  node      the definition's own choice (bbDsl ``choose_bid``)
  fallback  the shared fallback rules (:data:`FALLBACK`), used only where the
            definition has nothing: no node matches, or the path has left the tree
  opponent  the other side: always Pass

Strict mode (new research) makes a table unscorable when a call cannot be trusted:
bbDsl reports that the chosen node has a condition it does not check, or that an
override which may change the call was not run (undecided, prose only, or applied
but ignored by the opening ``selection_rules`` -- unless the rules state the seat or
vulnerability case themselves with ``seat`` / ``vul_us`` / ``vul_them``, D2
2026-12-06). Legacy mode keeps bidding and
only records the flag. A pass while the side owes a call, or an auction that does
not end within :data:`CALL_LIMIT` calls, is unscorable in strict mode too.

Peeking: a decision sees its own hand, the calls so far and the bidding context
(seat, vulnerability, previous passes), nothing else.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from bbdsl.core.contexts import BiddingContext

from tcwsim.bidding.auction import Auction, Contract, cheapest, partner
from tcwsim.engine.hand import SUITS, Hand
from tcwsim.engine.public import from_bb, to_bb
from tcwsim.engine.system import DefinitionBidder
from tcwsim.report import records as R

CALL_LIMIT = 40
FALLBACK = "fallback-v1"
GAME = {"C": 5, "D": 5, "H": 4, "S": 4, "N": 3}
FORCING = {"one_round", "game", "slam"}
_REL = {("none", "NS"): "none", ("none", "EW"): "none", ("both", "NS"): "both",
        ("both", "EW"): "both", ("NS", "NS"): "us", ("NS", "EW"): "them",
        ("EW", "NS"): "them", ("EW", "EW"): "us"}


@dataclass
class Table:
    dealer: str
    vul: str
    side: str
    calls: list[str]
    contract: Contract | None
    trace: list[R.CallTrace]
    state: str                     # R.DONE / R.FALLBACK_DONE / R.UNSCORABLE
    reason: str = ""
    flags: list[str] = field(default_factory=list)
    side_calls: int = 0            # calls made by the bidding side
    fallback_bids: int = 0         # non-pass calls chosen by the fallback
    fallback_passes: int = 0       # passes because the definition said nothing
    skipped: list[str] = field(default_factory=list)   # what bbDsl could not run

    @property
    def opening_seat(self) -> int | None:
        for i, c in enumerate(self.calls):
            if c != "P":
                return i + 1 if i < 4 else None
        return None


def context(a: Auction, side: str, vul: str) -> BiddingContext:
    """What the next player of ``side`` knows beyond the tree (bbDsl B1)."""
    calls = a.calls
    first = next((i for i, c in enumerate(calls) if c != "P" and a.seat_of(i) in side), None)
    at = len(calls) if first is None else first
    bb = ["Pass" if c == "P" else to_bb(c) if c[0].isdigit() else c for c in calls]
    rho = bb[-1] if calls and a.seat_of(len(calls) - 1) not in side else None
    over = next((c for c in reversed(bb[:-1]) if c[0].isdigit()), None) if rho else None
    return BiddingContext(
        opening_seat=min(at, 3) + 1,
        vulnerability=_REL[(vul, side)],
        responder_passed=at >= 2,
        opponent_calls=tuple(c for i, c in enumerate(bb) if a.seat_of(i) not in side),
        rho_call=rho,
        rho_over=over,
    )


# ---------------------------------------------------------------- fallback v1
def fallback_call(me: Hand, a: Auction) -> tuple[str, str]:
    """The cheapest descriptive call for a player who owes one (PRD AUC-04).

    v1: a balanced hand (no singleton or void, at most one doubleton, no suit
    longer than five) bids the cheapest notrump; otherwise the longest suit
    (ties: the suit whose cheapest bid is lower). Pass when nothing is left
    below 7NT. Returns (call, rule id)."""
    last = a.last_bid()
    above = last[0] if last else None
    lens = me.lengths()
    balanced = min(lens) >= 2 and sorted(lens).count(2) <= 1 and max(lens) <= 5
    if balanced:
        call = cheapest("N", above)
        if call:
            return call, f"{FALLBACK}/nt"
    best = None
    for s in SUITS:
        call = cheapest(s, above)
        if call is None:
            continue
        key = (-me.n(s), int(call[0]), "CDHS".index(s))
        if best is None or key < best[0]:
            best = (key, call)
    if best:
        return best[1], f"{FALLBACK}/longest"
    return "P", f"{FALLBACK}/none"


# ---------------------------------------------------------------------- force
@dataclass
class Force:
    owed: str           # seat that owes a call
    kind: str           # one_round / game / slam


def _game_reached(a: Auction, side: str) -> bool:
    last = a.last_bid()
    if not last or last[1] not in side:
        return False
    call = last[0]
    return int(call[0]) >= GAME[call[1]]


def update_force(force: Force | None, seat: str, call: str, forcing: str,
                 a: Auction, side: str) -> Force | None:
    """After ``call`` by ``seat`` of the bidding side (already added to ``a``)."""
    if call != "P" and forcing in FORCING:
        if forcing == "one_round":
            return Force(partner(seat), forcing)
        return None if _game_reached(a, side) else Force(partner(seat), forcing)
    if force is None or seat != force.owed or call == "P":
        return force
    if force.kind == "one_round":
        return None
    if _game_reached(a, side):
        return None
    return Force(partner(seat), force.kind)


# ------------------------------------------------------------------ one table
def bid_table(hands: dict[str, Hand], bidder: DefinitionBidder, dealer: str = "N",
              vul: str = "none", side: str = "NS", *, mode: str = "strict",
              use_fallback: bool = True, inject: dict[int, str] | None = None) -> Table:
    """One table. ``inject`` forces opponent calls by position (0 = dealer's call),
    e.g. ``{1: "X"}`` with North dealing: East doubles North's opening (R2-3,
    AT-02). After an injected action bbDsl answers from the node's opponent
    cases; what it cannot decide is reported, as everywhere."""
    if mode not in ("legacy", "strict"):
        raise ValueError(mode)
    if side not in ("NS", "EW"):
        raise ValueError(side)
    a = Auction(dealer=dealer)
    path: list[str] = []
    trace: list[R.CallTrace] = []
    t = Table(dealer, vul, side, a.calls, None, trace, R.DONE)
    force: Force | None = None
    stop = ""

    while not a.is_over():
        if len(a.calls) >= CALL_LIMIT:
            t.flags.append(R.CALL_LIMIT)
            stop = stop or R.CALL_LIMIT
            break
        seat = a.next_seat
        if seat not in side:
            forced = (inject or {}).get(len(a.calls))
            if forced is not None:
                if not a.legal(forced, seat):
                    raise ValueError(f"injected call {forced} at {len(a.calls)} is illegal")
                trace.append(R.CallTrace(seat=seat, call=forced, intent=forced, layer="forced",
                                         rule_id="inject"))
                a.add(forced)
                continue
            trace.append(R.CallTrace(seat=seat, call="P", intent="P", layer="opponent",
                                     rule_id="uninterfered"))
            a.add("P")
            continue

        t.side_calls += 1
        before = force.kind if force else ""
        owed = force is not None and force.owed == seat
        sel, info = bidder.choose(hands[seat], path, context(a, side, vul))
        layer, rule, forcing, meaning, status = "node", "", "", "", ""
        if sel is not None and sel.via != "no_match":
            call = from_bb(sel.bid)
            rule = "/".join([*path, sel.bid])
            if info is not None:
                forcing, meaning = info.forcing or "", info.desc
                status = "" if info.status == "未標" else info.status
            skipped = [f"{rule}:{u}" for u in sel.unchecked] + [
                f"{rule}:{c.where}/{c.kind}" for c in sel.contexts]
            if skipped:
                t.skipped += skipped
                t.flags.append(R.UNSUPPORTED)
                stop = stop or (R.UNSUPPORTED if mode == "strict" else "")
        else:
            layer = "fallback"
            if sel is not None and (sel.unchecked or sel.contexts):
                # nothing matched, but an override not run might have matched
                t.skipped += [f"{'/'.join(path)}:{c.where}/{c.kind}" for c in sel.contexts]
                t.skipped += [f"{'/'.join(path)}:{u}" for u in sel.unchecked]
                t.flags.append(R.UNSUPPORTED)
                stop = stop or (R.UNSUPPORTED if mode == "strict" else "")
            if owed and use_fallback:
                call, rule = fallback_call(hands[seat], a)
                if call != "P":
                    t.fallback_bids += 1
            else:
                call, rule = "P", f"{FALLBACK}/{'leaf' if sel is None else 'no_match'}"
                t.fallback_passes += 1

        legal = a.legal(call)
        disposition = "made"
        if not legal:
            t.flags.append(R.ILLEGAL)
            stop = stop or (R.ILLEGAL if mode == "strict" else "")
            disposition = "stopped" if mode == "strict" else "coerced_pass"
        intent = call
        if not legal:
            call = "P"
        if owed and call == "P":
            t.flags.append(R.FORCING_UNRESOLVED)
            stop = stop or (R.FORCING_UNRESOLVED if mode == "strict" else "")
        trace.append(R.CallTrace(seat=seat, call=call, intent=intent, legal=legal,
                                 disposition=disposition, layer=layer, rule_id=rule,
                                 status=status, meaning=meaning, forcing_before=before))
        if stop and mode == "strict":
            break
        a.add(call)
        if call != "P":
            path.append(to_bb(call))
        force = update_force(force, seat, call, forcing if layer == "node" else "", a, side)
        trace[-1].forcing_after = force.kind if force else ""

    if t.fallback_bids:
        t.state = R.FALLBACK_DONE
    if mode == "strict" and stop:
        t.state, t.reason = R.UNSCORABLE, stop
        return t
    t.contract = a.contract()           # legacy mode at the call limit: as reached
    return t
