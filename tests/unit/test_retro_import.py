"""P0 of the post-event review: reading a team-event workbook (synthetic data only).

The helper below writes a tiny workbook in the layout of the Taiwanese scoring
program (team sheets and R sheets). Names are made up.
"""

from __future__ import annotations

import openpyxl
import pytest

from tcwsim.dd.score import imps
from tcwsim.retro.contract import ADJUSTED, MISSING, PASSED, PLAYED, ResultError, parse_result
from tcwsim.retro.event import load_event, pair_boards
from tcwsim.retro.export import pair_rows, summary, write_import

EVENT = "測試盃"
SYM = {"S": "ª", "H": "©", "D": "¨", "C": "§"}
# a legal deal: each seat holds one whole suit
DEAL = {"N": {"S": "AKQJT98765432", "H": "", "D": "", "C": ""},
        "E": {"S": "", "H": "AKQJT98765432", "D": "", "C": ""},
        "S": {"S": "", "H": "", "D": "AKQJT98765432", "C": ""},
        "W": {"S": "", "H": "", "D": "", "C": "AKQJT98765432"}}


def ns(text: str, board: int) -> int | None:
    return parse_result(text).ns_score(board)


class Book:
    def __init__(self):
        self.wb = openpyxl.Workbook()
        self.wb.remove(self.wb.active)

    def put(self, ws, r, c, v):
        ws.cell(row=r + 1, column=c + 1, value=v)

    # ---- team sheet ---------------------------------------------------------
    def team_sheet(self, name, rounds, bam=None):
        """rounds: list of dict(round, team, opp, own_ns, own_ew, opp_ns, opp_ew, ns_room,
        boards=[(board, open_text, closed_text, mean)], bye=False, short=False,
        tie_sign=1, vp=(own, opp)). ``bam`` = (win, tie): the IMP cell shows the
        board-a-match display (+win / -win / tie_sign * tie) and the header the VP."""
        ws = self.wb.create_sheet(name)
        row = 0
        for rd in rounds:
            sign = 1 if rd["ns_room"] == "O" else -1
            o, c = ("開O", "閉C") if rd["ns_room"] == "O" else ("閉C", "開O")
            lines = []
            tot_ns = tot_ew = 0
            for b, ot, ct, mean in rd["boards"]:
                ons, cns = ns(ot, b), ns(ct, b)
                own_ns_room = ons if rd["ns_room"] == "O" else cns
                own_ew_room = cns if rd["ns_room"] == "O" else ons
                if ons is None or cns is None:
                    raw = None
                    nsi = ewi = 0
                else:
                    raw = own_ns_room - own_ew_room
                    nsi, ewi = imps(own_ns_room - mean), imps(mean - own_ew_room)
                tot_ns += nsi
                tot_ew += ewi
                lines.append((b, ot, ct, mean, ons, cns, raw, nsi, ewi))
            pos = sum(imps(x[6]) for x in lines if x[6] is not None and imps(x[6]) > 0)
            neg = -sum(imps(x[6]) for x in lines if x[6] is not None and imps(x[6]) < 0)
            self.put(ws, row, 0, rd["round"])
            self.put(ws, row, 2, f"{EVENT} ==> R{rd['round']}")
            self.put(ws, row + 3, 0, rd["team"])
            self.put(ws, row + 3, 2, f"NS: {rd['own_ns']}({o}) {tot_ns}")
            self.put(ws, row + 3, 12, rd["opp"])
            self.put(ws, row + 3, 14, f"NS: {rd['opp_ns']}({c}) 0")
            self.put(ws, row + 4, 2, f"EW: {rd['own_ew']}({c}) {tot_ew}")
            self.put(ws, row + 4, 14, f"EW: {rd['opp_ew']}({o}) 0")
            if bam is None:
                self.put(ws, row + 4, 21, pos)
                self.put(ws, row + 4, 26, neg)
            if rd.get("vp"):
                self.put(ws, row + 3, 21, rd["vp"][0])
                self.put(ws, row + 3, 26, rd["vp"][1])
            r = row + 6
            for b, ot, ct, mean, ons, cns, raw, nsi, ewi in lines:
                self.diagram(ws, r, 0, b, rd.get("short", False))
                for k, (text, score) in enumerate(((ot, ons), (ct, cns))):
                    shown = "" if score is None else f" {sign * score}"
                    self.put(ws, r + k, 11, f"{text}{shown}")
                self.put(ws, r + 2, 11, f"Dif: {'' if raw is None else raw}")
                if bam is None or raw is None:
                    shown_imp = 0 if raw is None else imps(raw)
                else:
                    shown_imp = (bam[0] if raw > 0 else -bam[0] if raw < 0
                                 else rd.get("tie_sign", 1) * bam[1])
                self.put(ws, r + 3, 11, f"IMP: {shown_imp}")
                self.put(ws, r, 12, "Mean:")
                self.put(ws, r + 1, 12, mean)
                self.put(ws, r + 2, 12, f"NS:{nsi}")
                self.put(ws, r + 3, 12, f"EW:{ewi}")
                field = [t for t in (ot, ct) if parse_result(t).kind in (PLAYED, PASSED)]
                for k, t in enumerate(field):  # frequency list, always NS scores
                    self.put(ws, r + k, 14, t)
                    self.put(ws, r + k, 15, ns(t, b))
                    self.put(ws, r + k, 16, imps(ns(t, b) - mean))
                    self.put(ws, r + k, 17, 1)
                r += 26
            row = r + 2
        return ws

    def diagram(self, ws, r, c, board, short=False):
        self.put(ws, r, c, "#")
        self.put(ws, r, c + 1, board)
        for seat, (r0, cs) in {"N": (r, c + 2), "W": (r + 4, c), "E": (r + 4, c + 10),
                               "S": (r + 8, c + 2)}.items():
            for i, suit in enumerate("SHDC"):
                self.put(ws, r0 + i, cs, SYM[suit])
                cards = DEAL[seat][suit]
                if short and (seat, suit) in (("N", "S"), ("E", "H")):
                    cards = cards[:-1]  # two hands short: the reader cannot repair it
                self.put(ws, r0 + i, cs + 1, cards or "-")

    # ---- R sheet --------------------------------------------------------------
    def r_sheet(self, rnd, matches):
        """matches: list of (left, right, left_ns_room, left_ns, left_ew, right_ns, right_ew,
        boards=[(board, left_ns_room_text, other_room_text, mean)])"""
        ws = self.wb.create_sheet(f"R{rnd}")
        row = 0
        for left, right, room, lns, lew, rns, rew, boards in matches:
            o, c = ("開O", "閉C") if room == "O" else ("閉C", "開O")
            self.put(ws, row, 0, "NS")
            self.put(ws, row, 2, f"{lns}({o})")
            self.put(ws, row, 12, left)
            self.put(ws, row, 24, 1)
            self.put(ws, row, 29, right)
            self.put(ws, row, 33, "NS")
            self.put(ws, row, 35, f"{rns}({c})")
            self.put(ws, row + 1, 0, "EW")
            self.put(ws, row + 1, 2, f"{lew}({c})")
            r = row + 4
            for b, t1, t2, mean in boards:
                self.put(ws, r, 0, b)
                self.put(ws, r, 2, "NESW"[(b - 1) % 4])
                for col, t in ((6, t1), (18, t2)):
                    self.put(ws, r, col, t)
                    s = ns(t, b) or 0
                    self.put(ws, r, col + 6, max(s, 0))
                    self.put(ws, r, col + 9, max(-s, 0))
                self.put(ws, r, 46, f"NS{mean}" if mean >= 0 else f"EW{-mean}")
                r += 1
            row = r + 2

    def save(self, path):
        self.wb.save(path)
        return path


A, B = "甲一 甲二", "甲三 甲四"
C, D = "乙一 乙二", "乙三 乙四"
E, F = "丙一 丙二", "丙三 丙四"
R1 = [(1, "4SN4", "3SN4", 300), (2, "P", "2HE2", -50)]
R2 = [(1, "3NW3", "1NE-1", -100), (2, "A", "A", 0)]


def rd(rnd, team, opp, own_ns, own_ew, opp_ns, opp_ew, ns_room, boards, **more):
    return {"round": rnd, "team": team, "opp": opp, "own_ns": own_ns, "own_ew": own_ew,
            "opp_ns": opp_ns, "opp_ew": opp_ew, "ns_room": ns_room, "boards": boards, **more}


BYE = [(1, "", "", 0), (2, "", "", 0)]


def add_d_sheets(bk, rounds, tweak_mean=False):
    """D sheets as the scoring program prints them: per round, every team's block one
    after the other, the round title only once."""
    for rnd in rounds:
        ds = bk.wb.create_sheet(f"D{rnd}")
        out = 0
        for name in ("1甲隊", "2乙隊", "3丙隊"):
            vals = [list(r) for r in bk.wb[name].iter_rows(values_only=True)]
            titles = [i for i, r in enumerate(vals)
                      if len(r) > 2 and isinstance(r[2], str) and "==> R" in r[2]]
            start = next(i for i in titles if vals[i][2].endswith(f"R{rnd}"))
            end = next((t for t in titles if t > start), len(vals))
            for k, row in enumerate(vals[start:end]):
                for c, v in enumerate(row):
                    if v is not None and not (k == 0 and c == 2 and out):
                        ds.cell(row=out + k + 1, column=c + 1, value=v)
            out += end - start
        if tweak_mean and rnd == rounds[0]:  # one Mean printed differently on D1
            cell = next(c for row in ds.iter_rows() for c in row if c.value == "Mean:")
            below = ds.cell(row=cell.row + 1, column=cell.column)
            below.value = below.value + 10


def build(tmp_path, *, tamper=None, d=False):
    bk = Book()
    # round 1: team 1 (NS open) vs team 2; team 3 has a bye
    # round 2: team 1's NS pair sits in the CLOSED room, the pairs are re-formed
    # tamper "typo": 甲三 typed as 甲一 in round 1, on both teams' sheets
    b1 = "甲一 甲四" if tamper == "typo" else B
    bk.team_sheet("1甲隊", [
        rd(1, 1, 2, A, b1, D, C, "O", R1),
        rd(2, 1, 3, "甲一 甲三", "甲二 甲四", F, E, "C", R2, short=tamper == "short"),
    ])
    # the same matches from the other side: rooms swap, the other team's pairs
    r1_other = list(R1)
    if tamper == "conflict":
        r1_other[0] = (1, "4SN5", "3SN4", 300)
    bk.team_sheet("2乙隊", [
        rd(1, 2, 1, D, C, A, b1, "C", r1_other),
        rd(2, 2, 0, " ", " ", " ", " ", "O", BYE),
    ])
    bk.team_sheet("3丙隊", [
        rd(1, 3, 0, " ", " ", " ", " ", "O", BYE),
        rd(2, 3, 1, F, E if tamper != "blank" else " ", "甲一 甲三", "甲二 甲四", "O", R2),
    ])
    # R sheets: each match printed from both sides; the first result column is the
    # room of the left team's NS pair
    same = [(b, o, c, m) for b, o, c, m in R1]
    swap = [(b, c, o, m) for b, o, c, m in R1]
    bk.r_sheet(1, [(1, 2, "O", A, B, D, C, same), (2, 1, "C", D, C, A, B, swap)])
    same = [(b, o, c, m) for b, o, c, m in R2]
    swap = [(b, c, o, m) for b, o, c, m in R2]
    bk.r_sheet(2, [(1, 3, "C", "甲一 甲三", "甲二 甲四", F, E, swap),
                   (3, 1, "O", F, E, "甲一 甲三", "甲二 甲四", same)])
    if d:
        add_d_sheets(bk, (1, 2), tweak_mean=tamper == "d_mean")
    return bk.save(tmp_path / "event.xlsx")


# ---------------------------------------------------------------------------

@pytest.mark.parametrize("text,kind,contract,decl,tricks", [
    ("4SW-1 50", PLAYED, "4S", "W", 9),
    ("2SW3 -140", PLAYED, "2S", "W", 9),
    ("3NXS3", PLAYED, "3NX", "S", 9),
    ("4HXXE-2", PLAYED, "4HXX", "E", 8),
    ("P 0", PASSED, "passed", "", 0),
    ("A ", ADJUSTED, "adjusted", "", 0),
    (" ", MISSING, "missing", "", 0),
    (None, MISSING, "missing", "", 0),
])
def test_parse_result(text, kind, contract, decl, tricks):
    r = parse_result(text)
    assert (r.kind, r.contract, r.declarer, r.tricks) == (kind, contract, decl, tricks)


def test_result_scores():
    assert parse_result("3NN4").ns_score(12) == 630   # NS vulnerable
    assert parse_result("4HXW-3").ns_score(4) == 800  # both vulnerable
    assert parse_result("2SW3").ns_score(1) == -140
    assert parse_result("P").ns_score(1) == 0
    assert parse_result("A").ns_score(1) is None


@pytest.mark.parametrize("bad", ["4SW", "8SN7", "3NN2", "4ZN4"])
def test_parse_result_rejects(bad):
    with pytest.raises(ResultError):
        parse_result(bad)


def test_import_clean(tmp_path):
    ev = load_event(build(tmp_path))
    assert ev.problems == []
    assert ev.name == EVENT
    # every played table once, from both team sheets, byes left out
    assert len(ev.tables) == 8
    assert all(len(t.sources) == 2 for t in ev.tables.values())
    st = {(s.sheet, x.round, x.board): x.status for s in ev.sheets for x in ev.ledgers[s.sheet]}
    assert st[("3丙隊", 1, 1)] == "bye"
    assert st[("1甲隊", 2, 2)] == "adjusted"
    assert st[("1甲隊", 1, 2)] == "normal"  # passed out in one room


def test_same_board_number_in_two_rounds(tmp_path):
    ev = load_event(build(tmp_path))
    keys = {(k[1], k[3]) for k in ev.tables}
    assert (1, 1) in keys and (2, 1) in keys


def test_swapped_seats_sign(tmp_path):
    """Team 1 sits NS in the closed room in round 2: shown scores are flipped."""
    ev = load_event(build(tmp_path))
    x = next(x for x in ev.ledgers["1甲隊"] if (x.round, x.board) == (2, 1))
    assert x.header.own_ns.room == "C"
    assert x.open_ns == ns("3NW3", 1) and x.closed_ns == ns("1NE-1", 1)
    assert x.team_raw == x.closed_ns - x.open_ns


def test_pair_view_follows_reformed_pairs(tmp_path):
    ev = load_event(build(tmp_path))
    pb = pair_boards(ev, ("甲二", "甲一"))  # order of names does not matter
    assert [(p.line.round, p.direction, p.room) for p in pb] == [(1, "NS", "O"), (1, "NS", "O")]
    pb = pair_boards(ev, ("甲一", "甲三"))
    assert [(p.line.round, p.direction, p.room) for p in pb] == [(2, "NS", "C"), (2, "NS", "C")]
    assert pb[0].declared is False  # 1NT by East in the closed room
    assert pb[1].declared is None  # adjusted


def test_adjusted_is_not_flat(tmp_path):
    ev = load_event(build(tmp_path))
    x = next(x for x in ev.ledgers["1甲隊"] if (x.round, x.board) == (2, 2))
    assert x.team_imp == 0 and not x.is_flat


def test_conflict_is_kept(tmp_path):
    ev = load_event(build(tmp_path, tamper="conflict"))
    t = ev.tables[(EVENT, 1, (1, 2), 1, "O")]
    assert t.conflicts and "result" in t.conflicts[0]
    assert any("2乙隊 與 1甲隊 不同" in p for p in ev.problems)


def test_blank_names_are_reported(tmp_path):
    ev = load_event(build(tmp_path, tamper="blank"))
    assert any("名單空白" in p for p in ev.problems)
    x = next(x for x in ev.ledgers["3丙隊"] if (x.round, x.board) == (2, 1))
    assert x.status == "normal"


def test_write_import(tmp_path):
    ev = load_event(build(tmp_path))
    rows = write_import(ev, ("甲一", "甲二"), tmp_path / "out")
    assert len(rows) == 2
    assert rows[0]["dd_calc"].startswith("N:")
    text = (tmp_path / "out" / "check.md").read_text(encoding="utf-8")
    assert text.count("副數") == 3  # summary, round table, ButlerP coverage
    assert ev.scoring.kind == "IMP"


# --- board-a-match (plan reply B1) -------------------------------------------------
# team 1 NS sits in the open room. Round 1: a tie, a win by 10 points (1NT+1 120 vs
# 2S= 110) and a loss; round 2: a tie printed -2 on team 1's sheet and an adjusted board.
BAM_R1 = [(1, "4SN4", "4SN4", 300), (2, "1NN2", "2SN2", 100), (3, "2SN2", "4SN4", 200)]
BAM_R2 = [(1, "4SN4", "4SN4", 300), (2, "A", "A", 0)]


def build_bam(tmp_path, *, vp_ok=True):
    bk = Book()
    v1 = (7, 7) if vp_ok else (9, 5)
    bk.team_sheet("1甲隊", [rd(1, 1, 2, A, B, D, C, "O", BAM_R1, vp=v1),
                            rd(2, 1, 2, A, B, D, C, "O", BAM_R2, tie_sign=-1, vp=(2, 2))],
                  bam=(5, 2))
    bk.team_sheet("2乙隊", [rd(1, 2, 1, D, C, A, B, "C", BAM_R1, tie_sign=-1, vp=v1[::-1]),
                            rd(2, 2, 1, D, C, A, B, "C", BAM_R2, vp=(2, 2))],
                  bam=(5, 2))
    return bk.save(tmp_path / "bam.xlsx")


def test_bam_is_detected_from_the_vp(tmp_path):
    ev = load_event(build_bam(tmp_path))
    assert (ev.scoring.kind, ev.scoring.win, ev.scoring.tie) == ("BAM", 5, 2)
    assert ev.problems == []  # +2 and -2 ties, the 10-point win: all as printed


def test_bam_counts_from_the_raw_difference(tmp_path):
    ev = load_event(build_bam(tmp_path))
    pbs = pair_boards(ev, ("甲一", "甲二"))
    rows = pair_rows(ev, pbs)
    assert [r["outcome"] for r in rows] == ["平", "贏", "輸", "平", None]
    assert [r["team_value"] for r in rows] == [2, 5, 0, 2, None]
    text = "\n".join(summary(ev, ("甲一", "甲二"), rows))
    assert "贏 1、平 2、輸 1（正常打完的 4 副）；共 9 板分" in text
    assert "| 調整、輪空、缺桌 | 1 副" in text


def test_bam_with_wrong_vp_is_unknown(tmp_path):
    ev = load_event(build_bam(tmp_path, vp_ok=False))
    assert ev.scoring.kind == "未知"
    assert any("團隊分數計法未知" in p for p in ev.problems)
    rows = pair_rows(ev, pair_boards(ev, ("甲一", "甲二")))
    assert all(r["team_value"] is None for r in rows)
    assert "計分方式未知，不換算" in "\n".join(summary(ev, ("甲一", "甲二"), rows))


def test_imp_adjusted_board_is_not_a_flat_board(tmp_path):
    ev = load_event(build(tmp_path))
    rows = pair_rows(ev, pair_boards(ev, ("甲一", "甲三")))  # round 2: one adjusted
    text = "\n".join(summary(ev, ("甲一", "甲三"), rows))
    assert "（正常打完的 1 副）" in text and "| 調整、輪空、缺桌 | 1 副" in text


# --- sources checked and names (plan reply C1, C2) -----------------------------------

def _coverage(ev):
    return {c.source: (c.records, c.mismatches) for c in ev.coverage}


def test_d_sheets_are_compared(tmp_path):
    ev = load_event(build(tmp_path, d=True))
    boards = sum(len(v) for v in ev.ledgers.values())
    assert _coverage(ev)["D 頁"] == (boards, 0) and ev.problems == []
    assert _coverage(ev)["R 頁"][1] == 0


def test_a_d_sheet_difference_is_reported(tmp_path):
    ev = load_event(build(tmp_path, d=True, tamper="d_mean"))
    assert _coverage(ev)["D 頁"][1] == 1
    assert any("Mean D 頁與隊頁不同" in p for p in ev.problems)


def test_without_d_sheets_it_says_not_compared(tmp_path):
    ev = load_event(build(tmp_path))
    assert _coverage(ev)["D 頁"] == (None, None)
    lines = write_import(ev, ("甲一", "甲二"), tmp_path / "out")
    text = (tmp_path / "out" / "check.md").read_text(encoding="utf-8")
    assert lines and "| D 頁 |" in text and "尚未比對" in text


def test_typo_is_flagged_not_changed(tmp_path):
    ev = load_event(build(tmp_path, tamper="typo", d=True))
    assert any("第 1 圈 甲一 同時在" in w for w in ev.name_warnings)
    assert ev.problems == [] and ev.name_fixes == []
    assert [p.line.round for p in pair_boards(ev, ("甲三", "甲四"))] == []


def test_confirmed_fix_is_applied(tmp_path):
    from tcwsim.retro.names import read_fixes

    tsv = tmp_path / "name-fixes.tsv"
    tsv.write_text("event\tround\toriginal\tcorrected\tconfirmed_by\tdate\tnote\n"
                   "測試盃\t1\t甲一 甲四\t甲三 甲四\t教練\t2026-12-09\t入座時誤填\n",
                   encoding="utf-8")
    ev = load_event(build(tmp_path, tamper="typo", d=True), read_fixes(tsv))
    assert ev.name_warnings == [] and ev.problems == []
    assert len(ev.name_fixes) == 1 and "教練 2026-12-09 確認" in ev.name_fixes[0]
    assert [(p.line.round, p.line.board) for p in pair_boards(ev, ("甲三", "甲四"))] == [
        (1, 1), (1, 2)]


def test_fix_needs_a_confirmer(tmp_path):
    from tcwsim.retro.names import read_fixes

    tsv = tmp_path / "name-fixes.tsv"
    tsv.write_text("event\tround\toriginal\tcorrected\tconfirmed_by\tdate\n"
                   "測試盃\t1\t甲一 甲四\t甲三 甲四\t\t2026-12-09\n", encoding="utf-8")
    with pytest.raises(ValueError, match="確認人"):
        read_fixes(tsv)


def test_butler_rows_follow_the_fix():
    from types import SimpleNamespace

    from tcwsim.retro.event import ButlerRow, butler_of
    from tcwsim.retro.names import NameFix, apply_fixes

    butler = [ButlerRow(5, "成", ("甲一", "乙二"), 32, 36),
              ButlerRow(5, "成", ("丙一", "乙二"), 8, -1)]
    h = SimpleNamespace(**{a: SimpleNamespace(names=()) for a in
                           ("own_ns", "opp_ns", "opp_ew")},
                        own_ew=SimpleNamespace(names=("丙一", "乙二")))
    sheet = SimpleNamespace(rounds={5: h})
    fix = NameFix("盃", 5, ("丙一", "乙二"), ("甲一", "乙二"), "我", "今天")
    done, problems = apply_fixes("盃", [sheet], butler, [fix])
    assert problems == [] and "ButlerP 1 列" in done[0]
    b = butler_of(SimpleNamespace(butler=butler), ("甲一", "乙二"))
    assert (b.boards, b.total) == (40, 35)
