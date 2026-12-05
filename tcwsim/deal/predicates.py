"""Hand conditions for opportunity counts (plan R1-6, VAR-03).

Each condition has a plain reference version on one ``Hand`` and, where frequency
counts need speed, a vectorised version on a ``DealBatch``. Tests check the two agree
on fixed boundary hands and on random batches (seed and sample size fixed in the
test; a change of condition means re-running it).

The vectorised versions are *coarse filters*: they may let through boards that turn
out not to be opportunities (the definition is asked afterwards), but must never drop
a real one. ``may_open_1m`` is a superset of every 1H/1S opening with 11-21 points.
"""

from __future__ import annotations

import numpy as np

from tcwsim.deal.dealer import RANKS, DealBatch
from tcwsim.engine.hand import SUITS, Hand

SEAT = {"N": 0, "E": 1, "S": 2, "W": 3}
MAJOR = {"S": 0, "H": 1}


# ------------------------------------------------------------------ reference
def hcp_in(h: Hand, lo: int, hi: int) -> bool:
    return lo <= h.hcp <= hi


def length_in(h: Hand, suit: str, lo: int, hi: int = 13) -> bool:
    return lo <= h.n(suit) <= hi


def support_min(h: Hand, major: str, k: int) -> bool:
    return h.n(major) >= k


def may_open_1m(h: Hand, lo: int = 11, hi: int = 21) -> bool:
    return lo <= h.hcp <= hi and max(h.n("S"), h.n("H")) >= 5


def may_be_1m_opportunity(north: Hand, south: Hand, k: int = 4) -> bool:
    """North may open a major in which South holds ``k``+ cards."""
    return may_open_1m(north) and any(north.n(m) >= 5 and south.n(m) >= k for m in "SH")


# ------------------------------------------------------------------ vectorised
def v_hcp_in(b: DealBatch, seat: str, lo: int, hi: int) -> np.ndarray:
    h = b.hcp[:, SEAT[seat]]
    return (h >= lo) & (h <= hi)


def v_may_open_1m(b: DealBatch, lo: int = 11, hi: int = 21) -> np.ndarray:
    ln = b.length[:, SEAT["N"], :]
    return v_hcp_in(b, "N", lo, hi) & ((ln[:, 0] >= 5) | (ln[:, 1] >= 5))


def v_may_be_1m_opportunity(b: DealBatch, k: int = 4) -> np.ndarray:
    ln, ls = b.length[:, SEAT["N"], :], b.length[:, SEAT["S"], :]
    fit = ((ln[:, 0] >= 5) & (ls[:, 0] >= k)) | ((ln[:, 1] >= 5) & (ls[:, 1] >= k))
    return v_may_open_1m(b) & fit


# ------------------------------------------------------------------ conversion
def hand_at(b: DealBatch, i: int, seat: str) -> Hand:
    """One hand of a batch as an engine ``Hand`` (cards in rank order)."""
    row = b.owner[i]
    s = SEAT[seat]
    return Hand({SUITS[k]: "".join(RANKS[r] for r in range(13) if row[k * 13 + r] == s)
                 for k in range(4)})
