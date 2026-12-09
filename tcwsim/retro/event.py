"""Load a whole team event: team sheets, R sheets, Butler table, cross-checks,
and the view of one pair (plan §3, §2.2)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from tcwsim.io.xls_hands import GridCell
from tcwsim.retro.contract import ADJUSTED, MISSING, PASSED, PLAYED
from tcwsim.retro.dsheet import D_SHEET, compare_d, read_d_sheet
from tcwsim.retro.ledger import (
    BoardLedger,
    TableKey,
    TableResult,
    ledger_of,
    round_checks,
    table_results,
)
from tcwsim.retro.names import NameFix, apply_fixes, same_round_duplicates
from tcwsim.retro.rsheet import RTable, read_r_sheet
from tcwsim.retro.scoring import IMP, UNKNOWN, Scoring, detect
from tcwsim.retro.team_sheet import TeamSheet, read_team_sheet, team_sheet_names

_R = re.compile(r"^R(\d+)$")


@dataclass
class ButlerRow:
    team_no: int | None
    team: str
    names: tuple[str, str]
    boards: int | None
    total: int | None


@dataclass
class Event:
    path: str
    name: str
    sheets: list[TeamSheet]
    ledgers: dict[str, list[BoardLedger]]
    tables: dict[TableKey, TableResult]
    r_tables: list[RTable]
    butler: list[ButlerRow]
    problems: list[str] = field(default_factory=list)
    scoring: Scoring = IMP
    coverage: list[Coverage] = field(default_factory=list)
    name_fixes: list[str] = field(default_factory=list)  # confirmed corrections applied
    name_warnings: list[str] = field(default_factory=list)  # to confirm, nothing changed


@dataclass
class Coverage:
    """What one source of the workbook was checked against (plan reply C1)."""

    source: str
    method: str
    records: int | None  # None: not compared
    mismatches: int | None


def _int(t: str) -> int | None:
    try:
        return int(float(t))
    except ValueError:
        return None


def read_butler(rows: list[list[object]]) -> list[ButlerRow]:
    cell = GridCell(rows)
    out = []
    for r in range(cell.nrows):
        if cell(r, 4) and cell(r, 5) and _int(cell(r, 6)) is not None and _int(cell(r, 3)):
            out.append(ButlerRow(_int(cell(r, 3)), cell(r, 2), (cell(r, 4), cell(r, 5)),
                                 _int(cell(r, 6)), _int(cell(r, 9))))
    return out


def load_event(path: str | Path, fixes: list[NameFix] | None = None) -> Event:
    """``fixes``: confirmed name corrections, applied before anything is matched."""
    import openpyxl

    path = Path(path)
    book = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
    problems: list[str] = []
    try:
        def rows(n: str) -> list[list[object]]:
            return [list(r) for r in book[n].iter_rows(values_only=True)]

        sheets = [read_team_sheet(path, n, rows(n)) for n in team_sheet_names(book.sheetnames)]
        r_tables: list[RTable] = []
        for n in book.sheetnames:
            m = _R.match(n)
            if m:
                r_tables += read_r_sheet(int(m.group(1)), rows(n), problems)
        butler = read_butler(rows("ButlerP")) if "ButlerP" in book.sheetnames else []
        d_sheets = []
        for n in book.sheetnames:
            m = D_SHEET.match(n)
            if m:
                d_sheets += read_d_sheet(path, n, int(m.group(1)), rows(n))
        names = list(book.sheetnames)
    finally:
        book.close()
    event = sheets[0].event if sheets else path.stem
    fixed, fix_problems = apply_fixes(event, sheets + d_sheets, butler, fixes or [])
    problems += fix_problems
    ledgers = {s.sheet: ledger_of(s) for s in sheets}
    scoring = detect(sheets, ledgers)
    if scoring.kind == UNKNOWN:
        problems.append(f"團隊分數計法未知（{scoring.evidence}）：團隊分只列原始分差")
    team_start = len(problems)
    for s in sheets:
        problems += s.problems
        for x in ledgers[s.sheet]:
            msg = scoring.check(x.team_raw, x.team_imp)
            if msg:
                x.problems.append(f"{s.sheet} R{x.round} B{x.board}：{msg}")
            problems += x.problems
        problems += round_checks(s, ledgers[s.sheet])
    tables = table_results(sheets, ledgers)
    for (_, rnd, match, board, room), t in sorted(tables.items(), key=lambda kv: kv[0][1:]):
        problems += [f"R{rnd} 第 {board} 牌 {'開' if room == 'O' else '閉'}室 {match}：{c}"
                     for c in t.conflicts]
    team_problems = len(problems) - team_start
    ev = Event(str(path), event, sheets, ledgers, tables, r_tables, butler, problems, scoring,
               name_fixes=fixed, name_warnings=same_round_duplicates(sheets))
    r_problems = check_r_sheets(ev)
    d_compared, d_problems = compare_d(sheets, d_sheets)
    ev.problems += r_problems + d_problems
    boards = sum(len(v) for v in ledgers.values())
    ev.coverage = [
        Coverage("隊頁", "逐副重算合約分、Dif、團隊分、對 Mean、全場分布；逐圈合計", boards,
                 team_problems),
        Coverage("R 頁", "每桌結果與分數對隊頁（兩次印刷）", len(r_tables) or None,
                 len(r_problems) if r_tables else None),
        Coverage("D 頁", "逐隊逐副：兩室結果與分數、Dif、IMP、Mean、對場、全場分布、牌、表頭",
                 d_compared or None, len(d_problems) if d_sheets else None),
        Coverage("ButlerP", "只核所選這一對的副數與對場合計（見上方摘要）", len(butler) or None,
                 None),
        *(Coverage(n, "尚未比對", None, None) for n in names
          if n in ("Hands", "Freq", "FreqD", "ButlerI", "Players", "Swiss R", "Swiss T")),
    ]
    return ev


def check_r_sheets(ev: Event) -> list[str]:
    """Each table result of the team sheets against the R sheets (both printings)."""
    problems = []
    seen: dict[TableKey, int] = {}
    for rt in ev.r_tables:
        if None in rt.teams:
            continue
        key = (ev.name, rt.round, tuple(sorted(rt.teams)), rt.board, rt.room)
        seen[key] = seen.get(key, 0) + 1
        tr = ev.tables.get(key)
        where = f"R{rt.round} 第 {rt.board} 牌 {'開' if rt.room == 'O' else '閉'}室 {rt.teams}"
        if tr is None:
            if rt.result.kind not in (ADJUSTED, MISSING):  # byes are left out of the ledger
                problems.append(f"{where}：R 頁有、隊頁沒有")
            continue
        if rt.result.text.split()[:1] != tr.result.text.split()[:1]:
            problems.append(f"{where}：R 頁 {rt.result.text!r}、隊頁 {tr.result.text!r}")
        elif tr.result.kind in (PLAYED, PASSED) and rt.ns_score != tr.ns_score:
            problems.append(f"{where}：R 頁 NS {rt.ns_score}、隊頁 {tr.ns_score}")
    missing = [k for k in ev.tables if k not in seen]
    if ev.r_tables and missing:
        problems.append(f"隊頁有 {len(missing)} 桌在 R 頁找不到，例如 {missing[0]}")
    return problems


# --- one pair ----------------------------------------------------------------

@dataclass
class PairBoard:
    """One board played by the pair."""

    line: BoardLedger
    direction: str  # NS / EW
    room: str  # O / C
    field_imp: int | None  # vs Mean, as printed
    declared: bool | None  # None: passed out / adjusted / missing

    @property
    def result(self):
        return self.line.room_result(self.room)


def pair_boards(ev: Event, names: tuple[str, str]) -> list[PairBoard]:
    want = set(names)
    out = []
    for lines in ev.ledgers.values():
        for x in lines:
            h = x.header
            for pair, imp in ((h.own_ns, x.ns_imp), (h.own_ew, x.ew_imp)):
                if set(pair.names) == want:
                    res = x.room_result(pair.room)
                    declared = None
                    if res.kind == PLAYED:
                        declared = res.side == pair.direction
                    out.append(PairBoard(x, pair.direction, pair.room, imp, declared))
    out.sort(key=lambda p: (p.line.round, p.line.board))
    return out


def butler_of(ev: Event, names: tuple[str, str]) -> ButlerRow | None:
    """The pair's ButlerP row; rows of the same pair (e.g. after a name correction)
    are added up."""
    want = set(names)
    rows = [b for b in ev.butler if set(b.names) == want]
    if not rows:
        return None
    if len(rows) == 1:
        return rows[0]
    return ButlerRow(rows[0].team_no, rows[0].team, rows[0].names,
                     sum(b.boards or 0 for b in rows), sum(b.total or 0 for b in rows))
