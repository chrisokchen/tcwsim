"""``R1``..``Rn`` sheets: every match of a round, both rooms, absolute scores.

Layout (115 宏笙杯, verified 2026-12-08). A match block starts at a row with
``NS`` in col 0: col 2 ``<names>(開O|閉C)``, col 12 left team number, col 24 table,
col 29 right team number. The next row holds the left team's EW pair. Board rows
follow: col 0 board, col 6 result of the room where the left team's NS pair sat
(headed 公開室, but it is the closed room when that pair sat there), col 12 / 15 its
NS / EW score, col 18 / 24 / 27 the other room, col 46 datum (``NS580`` / ``EW280``),
col 47 / 48 IMPs against the datum of the left team's NS / EW pair. Every match is
printed twice, once from each team's side.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from tcwsim.io.xls_hands import GridCell
from tcwsim.retro.contract import Result, ResultError, parse_result

_ROOM = re.compile(r"^(.*?)\s*\((開O|閉C)\)\s*$")
_DATUM = re.compile(r"^(NS|EW)\s*(-?\d+)$")


@dataclass
class RTable:
    round: int
    teams: tuple[int, int]  # (left, right) as printed
    table: int | None
    board: int
    room: str  # O / C
    result: Result
    ns_score: int  # NS minus EW column
    datum_ns: int | None


def _int(t: str) -> int | None:
    try:
        return int(float(t))
    except ValueError:
        return None


def datum_ns(text: str) -> int | None:
    t = text.replace(" ", "")
    if t in ("0", ""):
        return 0 if t == "0" else None
    m = _DATUM.match(t)
    if not m:
        return None
    v = int(m.group(2))
    return v if m.group(1) == "NS" else -v


def read_r_sheet(rnd: int, rows: list[list[object]], problems: list[str]) -> list[RTable]:
    cell = GridCell(rows)
    out: list[RTable] = []
    r = 0
    while r < cell.nrows:
        if cell(r, 0) == "NS" and _ROOM.match(cell(r, 2)):
            left, right, table = _int(cell(r, 12)), _int(cell(r, 29)), _int(cell(r, 24))
            ns_room = _ROOM.match(cell(r, 2)).group(2)[-1]
            r += 1
            while r < cell.nrows and not (cell(r, 0) == "NS" and _ROOM.match(cell(r, 2))):
                b = _int(cell(r, 0))
                if b is not None and cell(r, 2) in ("N", "E", "S", "W"):
                    other = "C" if ns_room == "O" else "O"
                    for room, cres, cns, cew in ((ns_room, 6, 12, 15), (other, 18, 24, 27)):
                        try:
                            res = parse_result(cell(r, cres))
                        except ResultError as e:
                            problems.append(f"R{rnd} 第 {r + 1} 列：{e}")
                            res = parse_result("")
                        ns = (_int(cell(r, cns)) or 0) - (_int(cell(r, cew)) or 0)
                        out.append(RTable(rnd, (left, right), table, b, room, res, ns,
                                          datum_ns(cell(r, 46))))
                r += 1
            continue
        r += 1
    return out
