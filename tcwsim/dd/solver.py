"""Double-dummy solving via endplay (DDS)."""

from __future__ import annotations

from collections.abc import Sequence

from endplay.dds import calc_all_tables
from endplay.types import Deal, Denom, Player

STRAINS = "CDHSN"
SEATS = "NESW"
_DENOM = {"C": Denom.clubs, "D": Denom.diamonds, "H": Denom.hearts, "S": Denom.spades,
          "N": Denom.nt}
_PLAYER = {"N": Player.north, "E": Player.east, "S": Player.south, "W": Player.west}

DDTable = dict[str, dict[str, int]]  # seat -> strain (C/D/H/S/N) -> tricks


def dd_tables(deals: Sequence[str], chunk: int = 32) -> list[DDTable]:
    """Full double-dummy tables for PBN deal strings (``N:S.H.D.C ...``)."""
    out: list[DDTable] = []
    for i in range(0, len(deals), chunk):
        batch = [Deal(d) for d in deals[i : i + chunk]]
        for table in calc_all_tables(batch):
            out.append(
                {seat: {st: table[_DENOM[st], _PLAYER[seat]] for st in STRAINS}
                 for seat in SEATS}
            )
    return out
