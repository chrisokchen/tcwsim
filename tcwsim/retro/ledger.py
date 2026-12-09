"""One row per table result and one team ledger per board, with checks.

Plan ccwLog/1208plan-retroRepot-final_Opus55.md §3 (private): the key of a table
result is event + round + match + board + room; the same result printed on both
teams' sheets (and on the R sheets) is entered once, conflicts are kept, and byes,
adjusted scores and missing tables are flagged instead of being read as flat boards.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from tcwsim.dd.score import imps
from tcwsim.retro.contract import ADJUSTED, MISSING, PASSED, PLAYED, Result
from tcwsim.retro.team_sheet import RoundHeader, SheetBoard, TeamSheet

TableKey = tuple[str, int, tuple[int, int], int, str]  # event, round, match, board, room


@dataclass
class TableResult:
    key: TableKey
    result: Result
    ns_score: int | None
    ns_pair: tuple[str, ...]
    ew_pair: tuple[str, ...]
    ns_team: int | None
    ew_team: int | None
    sources: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)


@dataclass
class BoardLedger:
    """One board seen from one team: both rooms, the team swing, both pairs vs the field."""

    event: str
    round: int
    board: int
    team: int | None
    opp: int | None
    sheet: str
    header: RoundHeader
    src: SheetBoard
    open_ns: int | None
    closed_ns: int | None
    team_raw: int | None  # own NS pair's room minus own EW pair's room, NS scores
    team_imp: int | None  # as printed
    mean_ns: int | None
    ns_imp: int | None  # own NS pair vs Mean, as printed
    ew_imp: int | None
    freq_ns: list[tuple[Result, int | None, int]]  # result, NS score, tables
    status: str  # normal / bye / adjusted / missing
    problems: list[str] = field(default_factory=list)

    @property
    def ns_room(self) -> str:
        return self.header.own_ns.room

    @property
    def ew_room(self) -> str:
        return self.header.own_ew.room

    def room_result(self, room: str) -> Result:
        return self.src.open if room == "O" else self.src.closed

    def room_ns(self, room: str) -> int | None:
        return self.open_ns if room == "O" else self.closed_ns

    @property
    def is_flat(self) -> bool:
        """A natural flat board (not a bye or an adjusted score) of an IMP event; use
        ``Scoring.outcome`` for any event."""
        return self.status == "normal" and self.team_imp == 0


def _room_ns(res: Result, shown: int | None, sign: int, board: int, where: str,
             problems: list[str]) -> int | None:
    if res.kind in (ADJUSTED, MISSING):
        return None
    calc = res.ns_score(board)
    if shown is not None and calc != sign * shown:
        problems.append(f"{where}：合約 {res.text!r} 算得 NS {calc}，表上 {sign * shown}")
    return calc


def ledger_of(sheet: TeamSheet) -> list[BoardLedger]:
    out: list[BoardLedger] = []
    for sb in sheet.boards:
        h = sheet.rounds[sb.round]
        where = f"{sheet.sheet} R{sb.round} B{sb.board}"
        p = list(sb.problems) + list(sb.deal.problems)
        sign = h.sign
        open_ns = _room_ns(sb.open, sb.open_shown, sign, sb.board, where + " 開室", p)
        closed_ns = _room_ns(sb.closed, sb.closed_shown, sign, sb.board, where + " 閉室", p)
        kinds = (sb.open.kind, sb.closed.kind)
        no_names = all(x.is_bye for x in (h.own_ns, h.own_ew, h.opp_ns, h.opp_ew))
        if ADJUSTED not in kinds and MISSING not in kinds:
            status = "normal"
            blank = [f"{lab}{x.direction}" for lab, x in (("己隊", h.own_ns), ("己隊", h.own_ew),
                                                         ("對手", h.opp_ns), ("對手", h.opp_ew))
                     if x.is_bye]
            if blank:
                p.append(f"{where}：有結果但表頭名單空白（{'、'.join(blank)}）")
        elif no_names:
            status = "bye"
        elif ADJUSTED in kinds:
            status = "adjusted"
        else:
            status = "missing"
        team_raw = None
        if open_ns is not None and closed_ns is not None:
            own_ns_room = open_ns if h.own_ns.room == "O" else closed_ns
            own_ew_room = closed_ns if h.own_ns.room == "O" else open_ns
            team_raw = own_ns_room - own_ew_room
            if sb.dif is not None and sb.dif != team_raw:
                p.append(f"{where}：Dif 表上 {sb.dif}，重算 {team_raw}")
        mean_ns = sb.mean_shown  # Mean is always North-South, never flipped
        if status == "normal" and mean_ns is not None:
            ns_side = open_ns if h.own_ns.room == "O" else closed_ns
            ew_side = closed_ns if h.own_ns.room == "O" else open_ns
            if sb.ns_imp is not None and imps(ns_side - mean_ns) != sb.ns_imp:
                p.append(f"{where}：NS 對 Mean 表上 {sb.ns_imp}，重算 {imps(ns_side - mean_ns)}")
            if sb.ew_imp is not None and imps(mean_ns - ew_side) != sb.ew_imp:
                p.append(f"{where}：EW 對 Mean 表上 {sb.ew_imp}，重算 {imps(mean_ns - ew_side)}")
        freq_ns = []
        for f in sb.freq:
            ns = f.result.ns_score(sb.board) if f.result.kind in (PLAYED, PASSED) else None
            if ns is not None and f.shown_score is not None and ns != f.shown_score:
                p.append(f"{where} 分布：{f.result.text!r} 算得 NS {ns}，表上 {f.shown_score}")
            freq_ns.append((f.result, ns, f.tables))
        out.append(BoardLedger(
            event=sheet.event, round=sb.round, board=sb.board, team=h.team_no, opp=h.opp_no,
            sheet=sheet.sheet, header=h, src=sb, open_ns=open_ns, closed_ns=closed_ns,
            team_raw=team_raw, team_imp=sb.imp, mean_ns=mean_ns, ns_imp=sb.ns_imp,
            ew_imp=sb.ew_imp, freq_ns=freq_ns, status=status, problems=p,
        ))
    return out


def round_checks(sheet: TeamSheet, lines: list[BoardLedger]) -> list[str]:
    """Round totals printed in the header against the sum of the boards."""
    problems = []
    for rnd, h in sorted(sheet.rounds.items()):
        bl = [x for x in lines if x.round == rnd]
        if h.own_ns.is_bye:
            continue
        for pair, vals in ((h.own_ns, [x.ns_imp for x in bl]), (h.own_ew, [x.ew_imp for x in bl])):
            if pair.total is not None and None not in vals and sum(vals) != pair.total:
                problems.append(f"{sheet.sheet} R{rnd}：{pair.direction} 對場合計 {sum(vals)}，"
                                f"表頭 {pair.total}")
        timps = [x.team_imp for x in bl if x.team_imp is not None]
        got = (sum(v for v in timps if v > 0), -sum(v for v in timps if v < 0))
        if None not in h.imp and got != h.imp and all(x.status == "normal" for x in bl):
            problems.append(f"{sheet.sheet} R{rnd}：IMP 正負合計 {got}，表頭 {h.imp}")
    return problems


def table_results(sheets: list[TeamSheet], ledgers: dict[str, list[BoardLedger]]
                  ) -> dict[TableKey, TableResult]:
    """Every table result once, keyed by event + round + match + board + room."""
    out: dict[TableKey, TableResult] = {}
    for sh in sheets:
        for bl in ledgers[sh.sheet]:
            h = bl.header
            if h.team_no is None or h.opp_no is None or bl.status == "bye":
                continue
            match = tuple(sorted((h.team_no, h.opp_no)))
            for room in ("O", "C"):
                own_ns_here = h.own_ns.room == room
                ns_pair = h.own_ns.names if own_ns_here else h.opp_ns.names
                ew_pair = h.opp_ew.names if own_ns_here else h.own_ew.names
                key = (bl.event, bl.round, match, bl.board, room)
                tr = TableResult(key, bl.room_result(room), bl.room_ns(room), ns_pair, ew_pair,
                                 h.team_no if own_ns_here else h.opp_no,
                                 h.opp_no if own_ns_here else h.team_no, [sh.sheet])
                old = out.get(key)
                if old is None:
                    out[key] = tr
                    continue
                old.sources.append(sh.sheet)
                diff = [f for f in ("ns_score", "ns_pair", "ew_pair", "ns_team", "ew_team")
                        if getattr(old, f) != getattr(tr, f)]
                if old.result.text.split()[:1] != tr.result.text.split()[:1]:
                    diff.insert(0, "result")
                if diff:
                    old.conflicts.append(f"{sh.sheet} 與 {old.sources[0]} 不同：{', '.join(diff)}")
    return out
