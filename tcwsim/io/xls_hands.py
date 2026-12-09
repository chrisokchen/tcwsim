"""Parse deal diagrams of Taiwanese tournament scoring workbooks (.xls / .xlsx).

Layout (relative to the cell containing ``#`` at row r, column c; the board number
is in column c+1):

* North:  rows r..r+3,   suit symbol in c+2, cards in c+3
* West:   rows r+4..r+7, suit symbol in c,   cards in c+1
* East:   rows r+4..r+7, suit symbol in c+10, cards in c+11
* South:  rows r+8..r+11, suit symbol in c+2, cards in c+3
* Partial double-dummy table: header ``♣ ♦ ♥ ♠ N`` at (r+8, c+1);
  rows r+9..r+12 hold the seat letter in c and five values in c+1.
* Dealer letter inside the centre box: N (r+4, c+4), S (r+7, c+4),
  E (r+5, c+8), W (r+5, c+2).  Vulnerability glyph somewhere in the centre box
  (its cell shifts with the dealer letter): none = no glyph, ``+`` = all,
  ``I`` = one side vulnerable (NS and EW use the same glyph).

Suit symbols are Symbol-font code points: ``ª``=♠, ``©``=♥, ``¨``=♦, ``§``=♣.
Text in .xls is cp950 stored as 8-bit strings, which xlrd decodes as latin-1;
.xlsx text is already Unicode (read with openpyxl, see ``GridCell``).
All-digit holdings (e.g. 8532) are stored as numbers.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import xlrd

SUIT_SYMBOL = {"ª": "S", "©": "H", "¨": "D", "§": "C"}
SEATS = "NESW"
SUITS = "SHDC"
RANKS = "AKQJT98765432"
DD_STRAINS = ("C", "D", "H", "S", "N")  # column order of the sheet's DD table


@dataclass
class BoardRecord:
    """One board read from a workbook."""

    source: str
    board: int
    hands: dict[str, dict[str, str]]  # seat -> suit -> ranks (e.g. "AKT2")
    dd_sheet: dict[str, list[int | None]] = field(default_factory=dict)
    dealer_mark: str | None = None
    vul_mark: str | None = None
    problems: list[str] = field(default_factory=list)
    repairs: list[str] = field(default_factory=list)

    @property
    def card_count(self) -> int:
        return sum(len(v) for h in self.hands.values() for v in h.values())

    @property
    def is_empty(self) -> bool:
        return self.card_count == 0

    def pbn_deal(self) -> str:
        """Deal string in PBN form starting from North: ``N:S.H.D.C E S W``."""
        return "N:" + " ".join(
            ".".join(self.hands[seat].get(s, "") for s in SUITS) for seat in SEATS
        )

    def key(self) -> str:
        """Identity of the deal, used for de-duplication."""
        return self.pbn_deal()


def _fix_text(value: object) -> str:
    if isinstance(value, float):
        return str(int(value)) if value == int(value) else str(value)
    if isinstance(value, str):
        try:
            return value.encode("latin-1").decode("cp950")
        except (UnicodeEncodeError, UnicodeDecodeError):
            return value
    return str(value)


def normalise_holding(text: str) -> str:
    """Normalise one suit holding: drop separators, map 10 to T, sort by rank."""
    t = text.upper().replace("10", "T")
    t = re.sub(r"[\s\-—–_.,]", "", t)
    if t in ("", "VOID"):
        return ""
    return "".join(sorted(t, key=lambda ch: RANKS.index(ch) if ch in RANKS else 99))


class _Sheet:
    def __init__(self, sheet: xlrd.sheet.Sheet):
        self.s = sheet

    def __call__(self, r: int, c: int) -> str:
        if 0 <= r < self.s.nrows and 0 <= c < self.s.ncols:
            return _fix_text(self.s.cell_value(r, c)).strip()
        return ""


def _read_hand(cell: _Sheet, r0: int, csym: int, problems: list[str], seat: str):
    hand: dict[str, str] = {}
    for i in range(4):
        sym = cell(r0 + i, csym)
        if sym not in SUIT_SYMBOL:
            continue
        suit = SUIT_SYMBOL[sym]
        holding = normalise_holding(cell(r0 + i, csym + 1))
        bad = [ch for ch in holding if ch not in RANKS]
        if bad:
            problems.append(f"{seat}{suit} 含非法字元 {''.join(bad)!r}")
        hand[suit] = holding
    for suit in SUITS:
        if suit not in hand:
            problems.append(f"{seat} 缺少 {suit} 列")
            hand[suit] = ""
    return hand


def _read_dd(cell: _Sheet, r: int, c: int) -> dict[str, list[int | None]]:
    if "N" not in cell(r + 8, c + 1):
        return {}
    table: dict[str, list[int | None]] = {}
    for i in range(4):
        seat = cell(r + 9 + i, c)
        values = cell(r + 9 + i, c + 1).split()
        if seat in SEATS and len(values) == 5:
            # "~" (or "-" in some files) = not shown / cannot make one level
            table[seat] = [int(v) if v.isdigit() else None for v in values]
    return table


def _read_marks(cell: _Sheet, r: int, c: int) -> tuple[str | None, str | None]:
    dealer = None
    for (dr, dc), seat in {(4, 4): "N", (7, 4): "S", (5, 8): "E", (5, 2): "W"}.items():
        if cell(r + dr, c + dc) == seat:
            dealer = seat
    # The vulnerability glyph shifts with the dealer letter, so search the centre box.
    found = {cell(r + dr, c + dc) for dr in range(4, 8) for dc in range(2, 10)}
    vul = "+" if "+" in found else ("I" if "I" in found else None)
    return dealer, vul


class GridCell:
    """Cell reader over a list of rows (used for .xlsx sheets read by openpyxl)."""

    def __init__(self, rows: list[list[object]]):
        self.rows = rows
        self.nrows = len(rows)
        self.ncols = max((len(r) for r in rows), default=0)

    def __call__(self, r: int, c: int) -> str:
        if 0 <= r < self.nrows and 0 <= c < len(self.rows[r]):
            v = self.rows[r][c]
            if v is None:
                return ""
            if isinstance(v, float) and v == int(v):
                return str(int(v))
            return str(v).strip()
        return ""


def xlsx_rows(path: str | Path, sheet: str) -> list[list[object]] | None:
    """All cell values of one .xlsx sheet, or None if the sheet is missing."""
    import openpyxl

    book = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
    try:
        if sheet not in book.sheetnames:
            return None
        return [list(r) for r in book[sheet].iter_rows(values_only=True)]
    finally:
        book.close()


def board_anchors(cell, nrows: int, ncols: int) -> list[tuple[int, int, int]]:
    """(row, col, board) of every ``#`` cell followed by a board number."""
    out = []
    for r in range(nrows):
        for c in range(ncols):
            if cell(r, c) == "#" and cell(r, c + 1).isdigit():
                out.append((r, c, int(cell(r, c + 1))))
    return out


def read_board_at(cell, r: int, c: int, source: str) -> BoardRecord:
    """Read the deal diagram whose ``#`` cell is at (r, c).

    ``cell(r, c)`` returns the stripped text of a cell ("" when empty or outside).
    The same layout is used by the ``Hands`` sheet and the per-team sheets.
    """
    problems: list[str] = []
    hands = {
        "N": _read_hand(cell, r, c + 2, problems, "N"),
        "W": _read_hand(cell, r + 4, c, problems, "W"),
        "E": _read_hand(cell, r + 4, c + 10, problems, "E"),
        "S": _read_hand(cell, r + 8, c + 2, problems, "S"),
    }
    dealer, vul = _read_marks(cell, r, c)
    rec = BoardRecord(
        source=source,
        board=int(cell(r, c + 1)),
        hands=hands,
        dd_sheet=_read_dd(cell, r, c),
        dealer_mark=dealer,
        vul_mark=vul,
        problems=problems,
    )
    if not rec.is_empty:
        found = validate_deal(rec.hands)
        if found and not problems and repair_single_short_hand(rec.hands):
            rec.repairs.append(f"補全：{found[0]}，缺牌唯一歸屬")
        else:
            rec.problems.extend(found)
    return rec


def read_workbook(path: str | Path) -> list[BoardRecord]:
    """Read every board in the ``Hands`` sheet (.xls or .xlsx); [] if there is none."""
    path = Path(path)
    if path.suffix.lower() == ".xlsx":
        rows = xlsx_rows(path, "Hands")
        if rows is None:
            return []
        grid = GridCell(rows)
        return [read_board_at(grid, r, c, path.name)
                for r, c, _ in board_anchors(grid, grid.nrows, grid.ncols)]
    book = xlrd.open_workbook(str(path), on_demand=True)
    if "Hands" not in book.sheet_names():
        return []
    cell = _Sheet(book.sheet_by_name("Hands"))
    records = [read_board_at(cell, r, c, path.name)
               for r, c, _ in board_anchors(cell, cell.s.nrows, cell.s.ncols)]
    book.release_resources()
    return records


def validate_deal(hands: dict[str, dict[str, str]]) -> list[str]:
    """Return a list of problems; empty means 4 x 13 cards, 52 distinct cards."""
    problems = []
    seen: dict[str, str] = {}
    for seat in SEATS:
        n = sum(len(hands[seat][s]) for s in SUITS)
        if n != 13:
            problems.append(f"{seat} 有 {n} 張")
        for s in SUITS:
            for rank in hands[seat][s]:
                card = s + rank
                if card in seen:
                    problems.append(f"{card} 重複（{seen[card]}、{seat}）")
                seen[card] = seat
    if not problems and len(seen) != 52:
        problems.append(f"共 {len(seen)} 張")
    return problems


def repair_single_short_hand(hands: dict[str, dict[str, str]]) -> bool:
    """Fill a data-entry gap when the answer is unique.

    Applies only when no card is duplicated, exactly one seat has fewer than 13 cards,
    every other seat has exactly 13, and the missing cards number exactly the deficit.
    Returns True if the deal was repaired (``hands`` is modified in place).
    """
    seen = [s + r for seat in SEATS for s in SUITS for r in hands[seat][s]]
    if len(seen) != len(set(seen)):
        return False
    counts = {seat: sum(len(hands[seat][s]) for s in SUITS) for seat in SEATS}
    short = [seat for seat, n in counts.items() if n < 13]
    if len(short) != 1 or any(n != 13 for seat, n in counts.items() if seat != short[0]):
        return False
    missing = [s + r for s in SUITS for r in RANKS if s + r not in set(seen)]
    if len(missing) != 13 - counts[short[0]]:
        return False
    for card in missing:
        hands[short[0]][card[0]] += card[1]
    for s in SUITS:
        hands[short[0]][s] = normalise_holding(hands[short[0]][s])
    return True


# --- board number conventions ------------------------------------------------

_VUL_CYCLE = [
    "None", "NS", "EW", "All",
    "NS", "EW", "All", "None",
    "EW", "All", "None", "NS",
    "All", "None", "NS", "EW",
]


def dealer_of(board: int) -> str:
    return "NESW"[(board - 1) % 4]


def vulnerability_of(board: int) -> str:
    return _VUL_CYCLE[(board - 1) % 16]


def check_marks(rec: BoardRecord) -> list[str]:
    """Compare the sheet's dealer/vulnerability marks with the board-number rule."""
    problems = []
    if rec.dealer_mark and rec.dealer_mark != dealer_of(rec.board):
        problems.append(f"發牌者標記 {rec.dealer_mark} ≠ 板號推算 {dealer_of(rec.board)}")
    vul = vulnerability_of(rec.board)
    expected_mark = {"None": None, "All": "+"}.get(vul, "I")
    if rec.vul_mark != expected_mark:
        problems.append(f"身價標記 {rec.vul_mark!r} 與板號推算 {vul} 不符")
    return problems
