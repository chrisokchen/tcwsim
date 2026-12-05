"""Hands for the situation engine (ported from ccwLog/1203-1M4M-src/engine.py)."""

from __future__ import annotations

from dataclasses import dataclass

SUITS = "SHDC"
SUIT_NAME = {"S": "spades", "H": "hearts", "D": "diamonds", "C": "clubs"}
HCP = {"A": 4, "K": 3, "Q": 2, "J": 1}
VULS = ("none", "NS", "EW", "both")
ORDER = "AKQJT98765432"


@dataclass(frozen=True)
class Hand:
    suits: dict  # "S" -> "AKT92"

    @classmethod
    def from_pbn(cls, txt: str) -> Hand:
        return cls(dict(zip(SUITS, txt.split("."), strict=True)))

    def n(self, s: str) -> int:
        return len(self.suits[s])

    def lengths(self) -> list[int]:
        return [len(self.suits[s]) for s in SUITS]

    @property
    def hcp(self) -> int:
        return sum(HCP.get(c, 0) for v in self.suits.values() for c in v)

    def pbn(self) -> str:
        return ".".join(self.suits[s] for s in SUITS)

    def bb(self, hcp: int | None = None):
        """bbDsl BridgeHand; ``hcp`` replaces the point count used by the conditions."""
        from tcwsim.audit.core import se
        return se.BridgeHand(hcp=self.hcp if hcp is None else hcp,
                             **{SUIT_NAME[s]: list(self.suits[s]) for s in SUITS})

    def defence(self, trump: str) -> float:
        """Quick defensive tricks. Trumps: A, K (3+), Q (4+) one each. Side suits:
        AK 2, AQ 1.5, A or KQ 1, K with a small card 0.5; 6+ cards at most 1, 8+ none."""
        t = 0.0
        for s in SUITS:
            v = self.suits[s]
            if s == trump:
                t += ("A" in v) + ("K" in v and len(v) >= 3) + ("Q" in v and len(v) >= 4)
                continue
            a, k, q = "A" in v, "K" in v, "Q" in v
            x = 2 if a and k else 1.5 if a and q else 1 if a or (k and q) else \
                0.5 if k and len(v) >= 2 else 0
            if len(v) >= 8:
                x = 0
            elif len(v) >= 6:
                x = min(x, 1)
            t += x
        return t


def parse_deal(pbn: str) -> dict[str, Hand]:
    first, rest = pbn.split(":")
    i0 = "NESW".index(first)
    return {"NESW"[(i0 + k) % 4]: Hand.from_pbn(h) for k, h in enumerate(rest.split())}


def deal_pbn(hands: dict[str, Hand]) -> str:
    return "N:" + " ".join(hands[s].pbn() for s in "NESW")
