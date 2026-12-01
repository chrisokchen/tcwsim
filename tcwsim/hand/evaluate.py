"""Scalar hand evaluation and the per-seat "shown information" model."""

from __future__ import annotations

from dataclasses import dataclass, field

SUITS = "SHDC"
RANKS = "AKQJT98765432"
HCP = {"A": 4, "K": 3, "Q": 2, "J": 1}


@dataclass(frozen=True)
class Hand:
    """A 13-card hand; ``suits`` maps S/H/D/C to ranks in descending order."""

    suits: dict[str, str]

    @classmethod
    def from_pbn(cls, text: str) -> Hand:
        """``"K94.AKT2.K93.AK9"`` (S.H.D.C)."""
        parts = text.split(".")
        if len(parts) != 4:
            raise ValueError(f"bad PBN hand {text!r}")
        hand = cls(dict(zip(SUITS, parts)))
        if hand.cards != 13:
            raise ValueError(f"hand has {hand.cards} cards: {text!r}")
        return hand

    @property
    def cards(self) -> int:
        return sum(len(v) for v in self.suits.values())

    def length(self, suit: str) -> int:
        return len(self.suits[suit])

    @property
    def lengths(self) -> tuple[int, int, int, int]:
        return tuple(len(self.suits[s]) for s in SUITS)  # type: ignore[return-value]

    @property
    def hcp(self) -> int:
        return sum(HCP.get(r, 0) for v in self.suits.values() for r in v)

    @property
    def pattern(self) -> tuple[int, ...]:
        """Sorted shape, e.g. (5, 3, 3, 2)."""
        return tuple(sorted(self.lengths, reverse=True))

    @property
    def is_balanced(self) -> bool:
        return self.pattern in {(4, 3, 3, 3), (4, 4, 3, 2), (5, 3, 3, 2)}

    @property
    def is_semi_balanced(self) -> bool:
        return self.pattern in {(5, 4, 2, 2), (6, 3, 2, 2)}

    @property
    def controls(self) -> int:
        return sum({"A": 2, "K": 1}.get(r, 0) for v in self.suits.values() for r in v)

    @property
    def losing_tricks(self) -> int:
        """Standard LTC: top three cards per suit; a doubleton counts only A and K,
        a singleton only the A; a void has no loser."""
        total = 0
        for holding in self.suits.values():
            top = holding[: min(3, len(holding))]
            if len(holding) == 1:
                total += 0 if top == "A" else 1
            elif len(holding) == 2:
                total += 2 - sum(1 for r in top if r in "AK")
            elif len(holding) >= 3:
                total += 3 - sum(1 for r in top if r in "AKQ")
        return total

    def suits_by_length(self) -> list[str]:
        """Suits ordered longest first; ties broken by rank order S, H, D, C."""
        return sorted(SUITS, key=lambda s: (-len(self.suits[s]), SUITS.index(s)))

    def honours(self, suit: str, top: str = "AKQ") -> int:
        return sum(1 for r in self.suits[suit] if r in top)


def deal_hands(pbn_deal: str) -> dict[str, Hand]:
    """``"N:..."`` deal string -> seat -> Hand (any first seat is accepted)."""
    first, rest = pbn_deal.split(":")
    order = "NESW"
    start = order.index(first)
    seats = [order[(start + i) % 4] for i in range(4)]
    return {seat: Hand.from_pbn(h) for seat, h in zip(seats, rest.split())}


@dataclass
class Shown:
    """What a seat has shown so far: closed ranges for HCP and each suit length."""

    hcp: tuple[int, int] = (0, 37)
    length: dict[str, tuple[int, int]] = field(
        default_factory=lambda: {s: (0, 13) for s in SUITS}
    )

    def narrow(self, hcp: tuple[int, int] | None = None,
               **lengths: tuple[int, int]) -> Shown:
        """Intersect with new information; raises if the result is empty."""
        new_hcp = self.hcp if hcp is None else (max(self.hcp[0], hcp[0]),
                                                min(self.hcp[1], hcp[1]))
        new_len = dict(self.length)
        for suit, (lo, hi) in lengths.items():
            old = new_len[suit]
            new_len[suit] = (max(old[0], lo), min(old[1], hi))
        result = Shown(new_hcp, new_len)
        if not result.feasible:
            raise ValueError(f"contradictory information: {result}")
        return result

    @property
    def feasible(self) -> bool:
        if self.hcp[0] > self.hcp[1]:
            return False
        if any(lo > hi for lo, hi in self.length.values()):
            return False
        mins = sum(lo for lo, _ in self.length.values())
        maxs = sum(hi for _, hi in self.length.values())
        return mins <= 13 <= maxs

    def consistent_with(self, hand: Hand) -> list[str]:
        """Return the shown facts the actual hand violates (empty = consistent)."""
        out = []
        if not self.hcp[0] <= hand.hcp <= self.hcp[1]:
            out.append(f"HCP {hand.hcp} 不在 {self.hcp}")
        for s in SUITS:
            lo, hi = self.length[s]
            if not lo <= hand.length(s) <= hi:
                out.append(f"{s} {hand.length(s)} 張不在 {lo}–{hi}")
        return out
