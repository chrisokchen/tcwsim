"""Auction mechanics: legality, end of auction, final contract and declarer.

Calls are strings: "P", "X", "XX", or level + strain with strain in C/D/H/S/N
(e.g. "1N", "2C", "4S").
"""

from __future__ import annotations

from dataclasses import dataclass, field

SEATS = "NESW"
STRAINS = "CDHSN"
_SYMBOL = {"C": "♣", "D": "♦", "H": "♥", "S": "♠", "N": "NT"}


def is_bid(call: str) -> bool:
    return len(call) == 2 and call[0] in "1234567" and call[1] in STRAINS


def bid_rank(call: str) -> int:
    """1C=0 ... 7N=34."""
    return (int(call[0]) - 1) * 5 + STRAINS.index(call[1])


def cheapest(strain: str, above: str | None) -> str | None:
    """Cheapest legal bid in ``strain`` over the bid ``above`` (None = nothing bid)."""
    for level in range(1, 8):
        call = f"{level}{strain}"
        if above is None or bid_rank(call) > bid_rank(above):
            return call
    return None


def partner(seat: str) -> str:
    return SEATS[(SEATS.index(seat) + 2) % 4]


def same_side(a: str, b: str) -> bool:
    return a == b or partner(a) == b


def display(call: str) -> str:
    """Call as shown in tables: P, X, XX, 1♣ ... 3NT."""
    if is_bid(call):
        return call[0] + _SYMBOL[call[1]]
    return call


@dataclass
class Contract:
    level: int
    strain: str  # C/D/H/S/N
    doubled: int  # 0, 1, 2
    declarer: str

    def __str__(self) -> str:
        return f"{self.level}{_SYMBOL[self.strain]}{'X' * self.doubled} {self.declarer}"


@dataclass
class Auction:
    dealer: str
    calls: list[str] = field(default_factory=list)

    def seat_of(self, index: int) -> str:
        return SEATS[(SEATS.index(self.dealer) + index) % 4]

    @property
    def next_seat(self) -> str:
        return self.seat_of(len(self.calls))

    def last_bid(self) -> tuple[str, str] | None:
        """(call, seat) of the last bid, or None."""
        for i in range(len(self.calls) - 1, -1, -1):
            if is_bid(self.calls[i]):
                return self.calls[i], self.seat_of(i)
        return None

    def double_state(self) -> int:
        """0 none, 1 doubled, 2 redoubled — applying to the last bid."""
        state = 0
        for i in range(len(self.calls) - 1, -1, -1):
            c = self.calls[i]
            if is_bid(c):
                return state
            if c == "X":
                state = max(state, 1)
            elif c == "XX":
                state = 2
        return state

    def is_over(self) -> bool:
        n = len(self.calls)
        if self.last_bid() is None:
            return n >= 4  # passed out
        return self.calls[-3:] == ["P"] * 3 and n >= 4

    def legal(self, call: str, seat: str | None = None) -> bool:
        seat = seat or self.next_seat
        if self.is_over():
            return False
        if call == "P":
            return True
        last = self.last_bid()
        if is_bid(call):
            return last is None or bid_rank(call) > bid_rank(last[0])
        if last is None:
            return False
        state = self.double_state()
        if call == "X":
            return state == 0 and not same_side(seat, last[1])
        if call == "XX":
            return state == 1 and same_side(seat, last[1])
        return False

    def add(self, call: str) -> None:
        if not self.legal(call):
            raise ValueError(f"illegal call {call!r} after {self.calls}")
        self.calls.append(call)

    def contract(self) -> Contract | None:
        """Final contract, or None if passed out (auction must be over)."""
        last = self.last_bid()
        if last is None:
            return None
        call, seat = last
        strain = call[1]
        declarer = next(
            self.seat_of(i) for i, c in enumerate(self.calls)
            if is_bid(c) and c[1] == strain and same_side(self.seat_of(i), seat)
        )
        return Contract(int(call[0]), strain, self.double_state(), declarer)

    def table(self) -> list[str]:
        """Markdown rows in the Bridge/memory.md format: 次序 | 北 | 東 | 南 | 西,
        one round per row, the third closing pass shown as '='."""
        cells = [""] * SEATS.index(self.dealer) + [display(c) for c in self.calls]
        if self.is_over():  # third closing pass (or fourth pass when passed out)
            cells[-1] = "="
        rows = ["| 次序 | 北 | 東 | 南 | 西 |", "| --- | --- | --- | --- | --- |"]
        for r in range(0, len(cells), 4):
            chunk = cells[r : r + 4] + [""] * (4 - len(cells[r : r + 4]))
            rows.append(f"| {r // 4 + 1} | " + " | ".join(chunk) + " |")
        return rows
