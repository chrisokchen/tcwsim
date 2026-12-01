"""Vectorised deal generator with unbiased conditioning (whole-deal rejection sampling).

Card index 0..51: suit = idx // 13 (0=S, 1=H, 2=D, 3=C), rank = idx % 13 (0=A ... 12=2).
Seat index 0..3 = N, E, S, W.

Usage::

    from tcwsim.deal.dealer import Dealer, hcp_between, balanced

    dealer = Dealer(seed=42)
    cond = lambda b: hcp_between(b, "E", 15, 17) & balanced(b, "E")
    deals = dealer.deal(1000, condition=cond)      # list of PBN strings "N:..."
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

SEATS = "NESW"
SUITS = "SHDC"
RANKS = "AKQJT98765432"
_HCP_OF_RANK = np.array([4, 3, 2, 1] + [0] * 9, dtype=np.int8)
HCP_OF_CARD = np.tile(_HCP_OF_RANK, 4)  # shape (52,)
SUIT_OF_CARD = np.repeat(np.arange(4), 13)  # shape (52,)


@dataclass
class DealBatch:
    """A batch of B deals with precomputed features.

    owner[b, card]   -> seat index holding the card
    hcp[b, seat]     -> high-card points
    length[b, seat, suit] -> suit length
    """

    owner: np.ndarray
    hcp: np.ndarray
    length: np.ndarray

    def __len__(self) -> int:
        return self.owner.shape[0]

    def pbn(self, i: int) -> str:
        hands = []
        for seat in range(4):
            parts = []
            for s in range(4):
                cards = np.nonzero(self.owner[i, s * 13 : s * 13 + 13] == seat)[0]
                parts.append("".join(RANKS[r] for r in cards))
            hands.append(".".join(parts))
        return "N:" + " ".join(hands)


def make_batch(rng: np.random.Generator, size: int) -> DealBatch:
    perm = rng.permuted(np.tile(np.arange(52, dtype=np.int8), (size, 1)), axis=1)
    owner = np.empty((size, 52), dtype=np.int8)
    rows = np.arange(size)[:, None]
    owner[rows, perm] = (np.arange(52) // 13).astype(np.int8)[None, :]
    onehot = owner[:, :, None] == np.arange(4)[None, None, :]  # (B, 52, 4)
    hcp = np.einsum("bcs,c->bs", onehot, HCP_OF_CARD.astype(np.int32))
    length = np.stack(
        [onehot[:, SUIT_OF_CARD == s, :].sum(axis=1) for s in range(4)], axis=2
    )  # (B, seat, suit)
    return DealBatch(owner=owner, hcp=hcp.astype(np.int16), length=length.astype(np.int8))


Condition = Callable[[DealBatch], np.ndarray]


class Dealer:
    """Reproducible deal generator. Conditioning never biases the accepted deals:
    whole deals are generated uniformly and rejected if the condition fails."""

    def __init__(self, seed: int, batch_size: int = 50_000):
        self.seed = seed
        self.rng = np.random.default_rng(seed)
        self.batch_size = batch_size
        self.generated = 0  # deals drawn
        self.matched = 0  # deals drawn that satisfy the condition (before truncation)
        self.emitted = 0  # deals handed out (matched, truncated to the request)

    def batches(self, n: int, condition: Condition | None = None):
        """Yield DealBatch objects until ``n`` deals satisfying ``condition`` were produced."""
        remaining = n
        while remaining > 0:
            batch = make_batch(self.rng, self.batch_size)
            self.generated += len(batch)
            if condition is not None:
                keep = np.nonzero(condition(batch))[0]
                batch = DealBatch(batch.owner[keep], batch.hcp[keep], batch.length[keep])
            self.matched += len(batch)
            if len(batch) > remaining:
                batch = DealBatch(batch.owner[:remaining], batch.hcp[:remaining],
                                  batch.length[:remaining])
            self.emitted += len(batch)
            remaining -= len(batch)
            if len(batch):
                yield batch

    def deal(self, n: int, condition: Condition | None = None) -> list[str]:
        out: list[str] = []
        for batch in self.batches(n, condition):
            out.extend(batch.pbn(i) for i in range(len(batch)))
        return out

    @property
    def acceptance_rate(self) -> float:
        """Share of drawn deals satisfying the condition; independent of the request size
        (audit 2026-11-29 §4: the old figure divided emitted deals by drawn deals)."""
        return self.matched / self.generated if self.generated else 0.0

    @property
    def accepted(self) -> int:  # backwards-compatible name
        return self.emitted


# --- vectorised condition helpers -------------------------------------------

def _seat(seat: str) -> int:
    return SEATS.index(seat)


def hcp_between(b: DealBatch, seat: str, lo: int, hi: int) -> np.ndarray:
    h = b.hcp[:, _seat(seat)]
    return (h >= lo) & (h <= hi)


def length_between(b: DealBatch, seat: str, suit: str, lo: int, hi: int) -> np.ndarray:
    n = b.length[:, _seat(seat), SUITS.index(suit)]
    return (n >= lo) & (n <= hi)


def sorted_shape(b: DealBatch, seat: str) -> np.ndarray:
    """(B, 4) suit lengths sorted descending."""
    return -np.sort(-b.length[:, _seat(seat), :], axis=1)


def balanced(b: DealBatch, seat: str) -> np.ndarray:
    """4-3-3-3, 4-4-3-2 or 5-3-3-2."""
    s = sorted_shape(b, seat)
    return (s[:, 3] >= 2) & ((s[:, 0] == 4) | ((s[:, 0] == 5) & (s[:, 1] == 3)))


# --- opening model (shared by the opening-rate estimate and stratified dealing) ----

def would_open(b: DealBatch, seat: int | np.ndarray) -> np.ndarray:
    """Simple opening rule for every seat: 12+ HCP, or the rule of 20 (HCP + two
    longest suits >= 20), or a 6+ card suit with 5+ HCP (weak two / pre-empt)."""
    rows = np.arange(len(b))
    hcp = b.hcp[rows, seat]
    shape = -np.sort(-b.length[rows, seat, :], axis=1)
    return (hcp >= 12) | (hcp + shape[:, 0] + shape[:, 1] >= 20) |         ((shape[:, 0] >= 6) & (hcp >= 5))


def opens_nt(b: DealBatch, seat: int | np.ndarray, lo: int, hi: int) -> np.ndarray:
    """``seat`` holds a balanced lo-hi hand (and so, under the model, opens 1NT)."""
    rows = np.arange(len(b))
    hcp = b.hcp[rows, seat]
    shape = -np.sort(-b.length[rows, seat, :], axis=1)
    bal = (shape[:, 3] >= 2) & ((shape[:, 0] == 4) | ((shape[:, 0] == 5) & (shape[:, 1] == 3)))
    return bal & (hcp >= lo) & (hcp <= hi)


def east_opens_after(prior: int, lo: int, hi: int) -> Condition:
    """East is the first to open, with 1NT, after ``prior`` passes (0-3).

    prior=1: North dealt and passed; 2: West, North; 3: South, West, North."""
    passers = [(_seat("E") - j) % 4 for j in range(1, prior + 1)]

    def cond(b: DealBatch) -> np.ndarray:
        ok = opens_nt(b, _seat("E"), lo, hi)
        for s in passers:
            ok &= ~would_open(b, s)
        return ok

    return cond
