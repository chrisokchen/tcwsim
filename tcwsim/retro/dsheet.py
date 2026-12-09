"""D sheets (``D1``..``Dn``): one round, every team's block one after the other, in
the layout of a team sheet but with the round title printed only once. Each block is
read with the team-sheet reader and compared, field by field, with the team sheet of
the same team (plan §3.3: team sheets first, R and D sheets to check them)."""

from __future__ import annotations

import re
from pathlib import Path

from tcwsim.io.xls_hands import GridCell
from tcwsim.retro.team_sheet import SheetBoard, TeamSheet, read_team_sheet

D_SHEET = re.compile(r"^D(\d+)$")


def _team_no(v: object) -> int | None:
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return None


def read_d_sheet(path: str | Path, sheet: str, rnd: int, rows: list[list[object]]
                 ) -> list[TeamSheet]:
    """One TeamSheet per block; the sheet name is ``D<round>#<team number>``."""
    cell = GridCell(rows)
    event = cell(0, 2).split("==>")[0].strip()
    heads = [r for r in range(3, cell.nrows)
             if cell(r, 2).startswith("NS:") and _team_no(cell(r, 0)) is not None]
    out = []
    for i, h in enumerate(heads):
        start, end = h - 3, (heads[i + 1] - 3 if i + 1 < len(heads) else len(rows))
        sub = [list(r) for r in rows[start:end]]
        first = sub[0] + [None] * max(0, 3 - len(sub[0]))
        first[2] = f"{event} ==> R{rnd}"  # the block's own title, as on a team sheet
        sub[0] = first
        out.append(read_team_sheet(path, f"{sheet}#{_team_no(cell(h, 0))}", sub))
    return out


def _fields(b: SheetBoard) -> dict[str, object]:
    return {
        "開室": b.open.text.split()[:1], "閉室": b.closed.text.split()[:1],
        "開室分數": b.open_shown, "閉室分數": b.closed_shown, "Dif": b.dif, "IMP": b.imp,
        "Mean": b.mean_shown, "NS 對場": b.ns_imp, "EW 對場": b.ew_imp,
        "全場分布": [(f.result.text.split()[:1], f.shown_score, f.shown_imp, f.tables)
                 for f in b.freq],
        "牌": b.deal.hands,
    }


def compare_d(team_sheets: list[TeamSheet], d_sheets: list[TeamSheet]
              ) -> tuple[int, list[str]]:
    """(boards compared, problems). A board is keyed by team number, round, board."""
    index: dict[tuple[int | None, int, int], SheetBoard] = {}
    heads = {}
    for sh in team_sheets:
        for b in sh.boards:
            h = sh.rounds.get(b.round)
            if h is not None:
                index[(h.team_no, b.round, b.board)] = b
                heads[(h.team_no, b.round)] = h
    problems: list[str] = []
    compared = 0
    seen = set()
    for ds in d_sheets:
        for rnd, h in ds.rounds.items():
            th = heads.get((h.team_no, rnd))
            if th is not None:
                for name in ("own_ns", "own_ew"):
                    a, b = getattr(h, name), getattr(th, name)
                    if (set(a.names), a.room, a.total) != (set(b.names), b.room, b.total):
                        problems.append(f"{ds.sheet} R{rnd}：表頭 {a.direction} D 頁 "
                                        f"{' '.join(a.names)}({a.room}) {a.total}、隊頁 "
                                        f"{' '.join(b.names)}({b.room}) {b.total}")
        for b in ds.boards:
            h = ds.rounds.get(b.round)
            key = (h.team_no if h else None, b.round, b.board)
            seen.add(key)
            tb = index.get(key)
            if tb is None:
                problems.append(f"{ds.sheet} R{b.round} B{b.board}：D 頁有、隊頁沒有")
                continue
            compared += 1
            fa, fb = _fields(b), _fields(tb)
            for k in fa:
                if fa[k] != fb[k]:
                    problems.append(f"{ds.sheet} R{b.round} B{b.board}：{k} D 頁與隊頁不同")
    rounds = {r for ds in d_sheets for r in ds.rounds}
    missing = [k for k in index if k[1] in rounds and k not in seen]
    if missing:
        problems.append(f"隊頁有 {len(missing)} 副在 D 頁找不到，例如 {missing[0]}")
    return compared, problems
