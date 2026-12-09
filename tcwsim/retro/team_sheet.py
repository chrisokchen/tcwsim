"""Per-team sheets of a team-event workbook (e.g. sheet ``5<team name>``).

Layout, verified on 115 宏笙杯 (2026-12-08):

* One block per round, starting at a row whose column 2 holds ``<event> ==> R<n>``.
  Row +3: own team number (col 0), ``NS: <names>(開O|閉C) <pair IMP>`` (col 2),
  opponent number (col 12), opponent NS line (col 14), VP (cols 21, 26).
  Row +4: own ``EW:`` line (col 2), opponent EW line (col 14), IMP (cols 21, 26).
* One deal diagram per board, anchored at a ``#`` cell (r, c); same layout as the
  ``Hands`` sheet (see ``tcwsim.io.xls_hands``). Scoring cells to its right:
  (r, c+11) open-room result, (r+1, c+11) closed-room result, (r+2, c+11) ``Dif: x``,
  (r+3, c+11) ``IMP: x``; (r+1, c+12) Mean, (r+2, c+12) ``NS:x``, (r+3, c+12)
  ``EW:x``; frequency list from (r, c+14): result, score, IMP vs Mean, tables.
* The open room is always the first result row. The two room scores and Dif are
  shown from the side the team sits in the OPEN room: North-South when its NS
  pair is in the open room, East-West (signs flipped) otherwise. Mean and the
  frequency list are always North-South.
* ``NS:x`` / ``EW:x`` are the IMPs against the Mean of the team's NS pair and EW
  pair (whichever room each sat in).
* A bye round has blank names and blank results.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from tcwsim.io.xls_hands import BoardRecord, GridCell, board_anchors, read_board_at
from tcwsim.retro.contract import Result, ResultError, parse_result

_PAIR = re.compile(r"^(NS|EW):\s*(.*?)\s*\((開O|閉C)\)\s*(-?\d+)?\s*$")
_TITLE = re.compile(r"==>\s*R(\d+)")
_TAGGED = re.compile(r"^(Dif|IMP|NS|EW):\s*(-?\d+)?\s*$")


@dataclass
class PairLine:
    direction: str  # NS / EW
    names: tuple[str, ...]
    room: str  # O / C
    total: int | None

    @property
    def is_bye(self) -> bool:
        return not self.names


@dataclass
class RoundHeader:
    round: int
    row: int
    team_no: int | None
    opp_no: int | None
    own_ns: PairLine
    own_ew: PairLine
    opp_ns: PairLine
    opp_ew: PairLine
    vp: tuple[float | None, float | None]
    imp: tuple[int | None, int | None]

    @property
    def sign(self) -> int:
        """+1 when the sheet shows North-South scores for this round, else -1."""
        return 1 if self.own_ns.room == "O" else -1


@dataclass
class FreqLine:
    result: Result
    shown_score: int | None
    shown_imp: int | None
    tables: int


@dataclass
class SheetBoard:
    round: int
    board: int
    row: int
    col: int
    deal: BoardRecord
    open: Result
    closed: Result
    open_shown: int | None
    closed_shown: int | None
    dif: int | None
    imp: int | None
    mean_shown: int | None
    ns_imp: int | None
    ew_imp: int | None
    freq: list[FreqLine] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


@dataclass
class TeamSheet:
    path: str
    sheet: str
    event: str
    rounds: dict[int, RoundHeader]
    boards: list[SheetBoard]
    problems: list[str] = field(default_factory=list)


def _int(text: str) -> int | None:
    t = text.strip()
    try:
        return int(float(t))
    except ValueError:
        return None


def _num(text: str) -> float | None:
    try:
        return float(text)
    except ValueError:
        return None


def _pair(text: str, where: str, problems: list[str]) -> PairLine:
    m = _PAIR.match(text)
    if not m:
        problems.append(f"{where}：看不懂的配對列 {text!r}")
        return PairLine("", (), "", None)
    direction, names, room, total = m.groups()
    return PairLine(direction, tuple(names.split()), room[-1],
                    int(total) if total is not None else None)


def _tagged(text: str, tag: str) -> int | None:
    m = _TAGGED.match(text)
    if not m or m.group(1) != tag:
        return None
    return int(m.group(2)) if m.group(2) is not None else None


def _shown(text: str) -> int | None:
    parts = text.split()
    return _int(parts[1]) if len(parts) > 1 else None


def _result(text: str, where: str, problems: list[str]) -> Result:
    try:
        return parse_result(text)
    except ResultError as e:
        problems.append(f"{where}：{e}")
        return parse_result("")


def read_team_sheet(path: str | Path, sheet: str, rows: list[list[object]]) -> TeamSheet:
    """Parse one per-team sheet given its cell values (rows of openpyxl values)."""
    cell = GridCell(rows)
    problems: list[str] = []
    titles = [(r, int(_TITLE.search(cell(r, 2)).group(1)))
              for r in range(cell.nrows) if _TITLE.search(cell(r, 2))]
    event = cell(titles[0][0], 2).split("==>")[0].strip() if titles else ""
    rounds: dict[int, RoundHeader] = {}
    for r, rnd in titles:
        where = f"{sheet} R{rnd}"
        rounds[rnd] = RoundHeader(
            round=rnd, row=r,
            team_no=_int(cell(r + 3, 0)), opp_no=_int(cell(r + 3, 12)),
            own_ns=_pair(cell(r + 3, 2), where, problems),
            own_ew=_pair(cell(r + 4, 2), where, problems),
            opp_ns=_pair(cell(r + 3, 14), where, problems),
            opp_ew=_pair(cell(r + 4, 14), where, problems),
            vp=(_num(cell(r + 3, 21)), _num(cell(r + 3, 26))),
            imp=(_int(cell(r + 4, 21)), _int(cell(r + 4, 26))),
        )
    starts = [r for r, _ in titles] + [cell.nrows]
    boards: list[SheetBoard] = []
    for r, c, num in board_anchors(cell, cell.nrows, cell.ncols):
        idx = max((i for i, s in enumerate(starts[:-1]) if s <= r), default=None)
        if idx is None:
            problems.append(f"{sheet}：第 {r + 1} 列的牌不在任何一圈之內")
            continue
        rnd = titles[idx][1]
        where = f"{sheet} R{rnd} B{num}"
        bp: list[str] = []
        sb = SheetBoard(
            round=rnd, board=num, row=r, col=c,
            deal=read_board_at(cell, r, c, f"{Path(path).name}:{sheet}"),
            open=_result(cell(r, c + 11), where + " 開室", bp),
            closed=_result(cell(r + 1, c + 11), where + " 閉室", bp),
            open_shown=_shown(cell(r, c + 11)),
            closed_shown=_shown(cell(r + 1, c + 11)),
            dif=_tagged(cell(r + 2, c + 11), "Dif"),
            imp=_tagged(cell(r + 3, c + 11), "IMP"),
            mean_shown=_int(cell(r + 1, c + 12)),
            ns_imp=_tagged(cell(r + 2, c + 12), "NS"),
            ew_imp=_tagged(cell(r + 3, c + 12), "EW"),
            problems=bp,
        )
        k = 0
        while cell(r + k, c + 14):
            sb.freq.append(FreqLine(
                result=_result(cell(r + k, c + 14), where + " 分布", bp),
                shown_score=_int(cell(r + k, c + 15)),
                shown_imp=_int(cell(r + k, c + 16)),
                tables=_int(cell(r + k, c + 17)) or 0,
            ))
            k += 1
        boards.append(sb)
    return TeamSheet(str(path), sheet, event, rounds, boards, problems)


TEAM_SHEET = re.compile(r"^\d+\D")


def team_sheet_names(sheetnames: list[str]) -> list[str]:
    """Per-team sheets are named ``<team number><team name>``."""
    return [n for n in sheetnames if TEAM_SHEET.match(n)]


def read_team_workbook(path: str | Path, only: list[str] | None = None) -> list[TeamSheet]:
    """Every per-team sheet (or only the named ones) of a team-event .xlsx."""
    import openpyxl

    book = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
    try:
        names = team_sheet_names(book.sheetnames)
        if only is not None:
            names = [n for n in names if n in only]
        return [read_team_sheet(path, n, [list(r) for r in book[n].iter_rows(values_only=True)])
                for n in names]
    finally:
        book.close()
