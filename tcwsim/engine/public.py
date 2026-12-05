"""Public state of an auction (plan R1-5).

Everything here is derived from the calls alone, never from cards. Decision
functions receive ``Public.view()``, a copy, so a rule cannot change what the other
players see; each seat's private memory is a separate dict passed only to that seat
(the 12/03 engine kept all four seats' memories inside the public object).
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field

from tcwsim.bidding.auction import Auction, cheapest


def partner(seat: str) -> str:
    return "NESW"[("NESW".index(seat) + 2) % 4]


def level(call: str) -> int:
    return int(call[0])


def from_bb(bid: str) -> str:
    return "P" if bid == "Pass" else bid.replace("NT", "N")


def to_bb(call: str) -> str:
    return call[0] + "NT" if call[1:] == "N" else call


@dataclass
class Public:
    auction: Auction
    vul: str
    M: str = ""                  # major opened by North
    R: str = ""                  # South's first response (bbDsl spelling)
    ns_path: list = field(default_factory=list)
    interfered: bool = False     # East-West have bid or doubled
    shown: dict = field(default_factory=dict)   # seat -> {suit: minimum length shown}
    acts: dict = field(default_factory=dict)    # seat -> [actions], from calls only
    meanings: list = field(default_factory=list)  # public meaning of each call so far

    def show(self, seat: str, suit: str, k: int) -> None:
        d = self.shown.setdefault(seat, {})
        d[suit] = max(d.get(suit, 0), k)

    def act(self, seat: str, t: str) -> None:
        self.acts.setdefault(seat, []).append(t)

    def did(self, seat: str, t: str | None = None) -> bool:
        v = self.acts.get(seat, [])
        return bool(v) if t is None else t in v

    def view(self) -> Public:
        """A copy for a decision function: changing it changes nothing real."""
        return copy.deepcopy(self)


def legal_cheapest(pub: Public, s: str) -> str | None:
    last = pub.auction.last_bid()
    return cheapest(s, last[0] if last else None)


def observe(pub: Public, seat: str, call: str, meaning: str = "") -> None:
    """Update the public state before ``call`` is added to the auction."""
    a = pub.auction
    pa = partner(seat)
    pub.meanings.append(meaning)
    if seat in "NS":
        if not pub.interfered:
            if call != "P":
                pub.ns_path.append(to_bb(call))
                if len(pub.ns_path) == 1:
                    pub.M = call[1] if call in ("1H", "1S") else ""
                elif len(pub.ns_path) == 2:
                    pub.R = to_bb(call)
        else:
            pub.act(seat, {"P": "pass", "X": "double"}.get(call, "bid"))
        return
    if call == "P":
        if pub.did(pa, "takeout") and not pub.did(seat) and a.double_state() == 1:
            pub.act(seat, "convert")
        return
    pub.interfered = True
    side_acted = pub.did(seat) or pub.did(pa)
    if call == "X":
        pub.act(seat, "penalty" if side_acted else "takeout")
        return
    s = call[1]
    if not side_acted:
        pub.show(seat, s, 6 if level(call) >= 3 else 5)
        pub.act(seat, "overcall")
    elif pub.did(pa, "takeout") and not pub.did(seat):
        pub.show(seat, s, 4)
        pub.act(seat, "advance")
    else:
        pub.show(seat, s, max(3, pub.shown.get(seat, {}).get(s, 0)))
        pub.act(seat, "compete")
