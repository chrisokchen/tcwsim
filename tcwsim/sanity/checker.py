"""Sanity checker (plan M7), after Larsson (2021) p. 46.

Flags a finished auction when the final contract looks wrong for the combined hands:
  too_low      the declaring side has 26+ HCP but plays below game
               (or 33+ HCP below slam)
  too_high     the declaring side has 21 HCP or less but plays game or higher,
               without a 9+ card fit
  short_trump  suit contract with fewer than 7 trumps in the declaring side
  nt_with_fit  notrump contract while the declaring side has a 9+ card major fit
  not_longest  suit contract with a fit 2+ cards shorter than the side's longest fit
plus the engine's own checks (illegal calls, shown info contradicting the real hands,
contradictory updates of shown info, auctions cut off before they end) and a direct
check of forcing calls:
  forcing_passed  a call marked forcing was passed by partner after a pass by the
                  next opponent (an intervening bid or double releases the force)

Exceptions, as in GBB: contracts reached in competition (both sides bid) are not
flagged for too_low / not_longest, because the opponents may have taken the room.
"""

from __future__ import annotations

from dataclasses import dataclass

from tcwsim.bidding.auction import Contract, is_bid, same_side
from tcwsim.bidding.engine import State, consistency_violations

GAME_LEVEL = {"C": 5, "D": 5, "H": 4, "S": 4, "N": 3}


@dataclass(frozen=True)
class Flag:
    code: str
    detail: str


def side_fit(state: State, declarer: str) -> dict[str, int]:
    a, b = declarer, "NESW"[("NESW".index(declarer) + 2) % 4]
    return {s: state.hand(a).length(s) + state.hand(b).length(s) for s in "SHDC"}


def competitive(state: State, declarer: str) -> bool:
    """Did the other side make a bid after the 1NT opening?"""
    calls = state.auction.calls
    return any(is_bid(c) and not same_side(state.auction.seat_of(i), declarer)
               for i, c in enumerate(calls) if i > 0)


def check(state: State) -> list[Flag]:
    flags = [Flag("illegal", x) for x in state.illegal]
    flags += [Flag("shown_info", x) for x in consistency_violations(state)]
    flags += [Flag("inconsistent", x) for x in state.inconsistent]
    if state.status == "overlimit":
        flags.append(Flag("overlimit", " ".join(state.auction.calls)))
    calls = state.auction.calls
    for i in state.forcing:
        if i + 2 < len(calls) and calls[i + 1] == "P" and calls[i + 2] == "P":
            flags.append(Flag("forcing_passed",
                              f"{state.auction.seat_of(i)} {calls[i]} 迫叫，同伴 P"))
    c = state.auction.contract()
    if c is None:
        return flags
    partner = "NESW"[("NESW".index(c.declarer) + 2) % 4]
    hcp = state.hand(c.declarer).hcp + state.hand(partner).hcp
    return flags + contract_flags(c, hcp, side_fit(state, c.declarer),
                                  competitive(state, c.declarer))


def contract_flags(c: Contract, hcp: int, fit: dict[str, int], contested: bool) -> list[Flag]:
    """Flags that depend only on the final contract and the declaring side's hands.

    Shared with the system audit (tcwsim.audit), so both use one set of rules.
    ``hcp`` and ``fit`` (cards per suit S/H/D/C) are the declaring side's combined values.
    """
    flags: list[Flag] = []
    best = max(fit.values())
    game = c.level >= GAME_LEVEL[c.strain]
    if not contested and not game and hcp >= 26:
        flags.append(Flag("too_low", f"{hcp} 點停在 {c}"))
    if not contested and c.level < 6 and hcp >= 33:
        flags.append(Flag("too_low", f"{hcp} 點未叫滿貫（{c}）"))
    if game and hcp <= 21 and (c.strain == "N" or fit[c.strain] < 9):
        flags.append(Flag("too_high", f"{hcp} 點叫到 {c}"))
    if c.strain != "N" and fit[c.strain] < 7:
        flags.append(Flag("short_trump", f"{c} 只有 {fit[c.strain]} 張王牌"))
    if c.strain == "N" and max(fit["S"], fit["H"]) >= 9:
        flags.append(Flag("nt_with_fit", f"{c}，有 {max(fit['S'], fit['H'])} 張高花配合"))
    if c.strain != "N" and not contested and best - fit[c.strain] >= 2:
        flags.append(Flag("not_longest", f"{c} 王牌 {fit[c.strain]} 張，最長配合 {best} 張"))
    return flags
