"""Write the P0 import of one team event: table rows, one pair's boards, a check report.

Output goes to a private folder (the workbooks and these files carry real names).
"""

from __future__ import annotations

import collections
from pathlib import Path

from tcwsim.dd.solver import STRAINS, dd_tables
from tcwsim.io.xls_hands import dealer_of, vulnerability_of
from tcwsim.retro.event import Event, PairBoard, butler_of, pair_boards

SUIT_MARK = {"C": "♣", "D": "♦", "H": "♥", "S": "♠", "N": "NT"}


def _first(text: str) -> str:
    return text.split()[0] if text.strip() else ""


def _freq(pb: PairBoard) -> str:
    return "; ".join(f"{r.text.split()[0] if r.text.strip() else '空'}×{n}"
                     for r, _, n in pb.line.freq_ns)


def _dd_text(table: dict[str, dict[str, int]]) -> str:
    return " ".join(seat + ":" + ",".join(str(table[seat][s]) for s in STRAINS) for seat in "NESW")


def _sheet_dd(dd: dict[str, list[int | None]]) -> str:
    return " ".join(seat + ":" + ",".join("~" if v is None else str(v) for v in dd[seat])
                    for seat in "NESW" if seat in dd)


def pair_rows(ev: Event, pbs: list[PairBoard]) -> list[dict[str, object]]:
    deals = [pb.line.src.deal.pbn_deal() for pb in pbs]
    ok = [pb.line.src.deal.card_count == 52 and not pb.line.src.deal.problems for pb in pbs]
    solved = dd_tables([d for d, k in zip(deals, ok) if k]) if any(ok) else []
    it = iter(solved)
    rows = []
    for pb, deal, k in zip(pbs, deals, ok):
        x = pb.line
        other = "C" if pb.room == "O" else "O"
        res = pb.result
        sign = 1 if pb.direction == "NS" else -1
        own_score = x.room_ns(pb.room)
        team_dir = x.team_raw  # already from the team's side
        natural = x.status == "normal" and team_dir is not None
        sc = ev.scoring
        outcome = sc.outcome(team_dir) if natural else None
        rows.append({
            "round": x.round, "board": x.board,
            "dealer": dealer_of(x.board), "vul": vulnerability_of(x.board),
            "dir": pb.direction, "room": pb.room,
            "result": _first(res.text),
            "declarer": res.declarer,
            "role": {True: "做莊", False: "防守", None: "—"}[pb.declared],
            "other_result": _first(x.room_result(other).text),
            "own_score": None if own_score is None else sign * own_score,
            "mean_ns": x.mean_ns,
            "field_imp": pb.field_imp,
            "team_raw": team_dir, "team_imp": x.team_imp,
            "outcome": outcome, "team_value": sc.value(team_dir) if natural else None,
            "status": x.status,
            "flat_big": outcome == "平" and pb.field_imp is not None and abs(pb.field_imp) >= 5,
            "opposite": natural and (sc.sign(team_dir) or 0) * (pb.field_imp or 0) < 0,
            "deal": deal,
            "dd_sheet": _sheet_dd(x.src.deal.dd_sheet),
            "dd_calc": _dd_text(next(it)) if k else "",
            "freq": _freq(pb),
            "problems": " / ".join(x.problems),
        })
    return rows


def _tsv(path: Path, rows: list[dict[str, object]]) -> None:
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    cols = list(rows[0])
    lines = ["\t".join(cols)]
    for r in rows:
        lines.append("\t".join("" if r[c] is None else str(r[c]) for c in cols))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def table_rows(ev: Event) -> list[dict[str, object]]:
    out = []
    for key, t in sorted(ev.tables.items(), key=lambda kv: kv[0][1:]):
        _, rnd, match, board, room = key
        out.append({
            "round": rnd, "match": f"{match[0]}-{match[1]}", "board": board, "room": room,
            "result": t.result.text.split()[0] if t.result.text.strip() else "",
            "kind": t.result.kind, "ns_score": t.ns_score,
            "ns_team": t.ns_team, "ew_team": t.ew_team,
            "ns_pair": " ".join(t.ns_pair), "ew_pair": " ".join(t.ew_pair),
            "sources": ",".join(t.sources), "conflicts": " / ".join(t.conflicts),
        })
    return out


def summary(ev: Event, names: tuple[str, str], rows: list[dict[str, object]]) -> list[str]:
    """Team results in the event's own unit; win, tie and loss counted over boards
    played out normally only (adjusted, bye and missing boards are listed apart)."""
    def s(vals):
        return sum(v for v in vals if v is not None)

    sc = ev.scoring
    nat = [r for r in rows if r["outcome"] is not None]
    w, t, lo = (sum(r["outcome"] == o for r in nat) for o in ("贏", "平", "輸"))
    vals = [r["team_value"] for r in nat]
    fld = [r["field_imp"] for r in rows]
    dec = [r for r in rows if r["role"] == "做莊"]
    dfn = [r for r in rows if r["role"] == "防守"]
    other = [r for r in rows if r["role"] == "—"]
    b = butler_of(ev, names)
    seats = collections.Counter((r["round"], r["dir"], r["room"]) for r in rows)
    by_round: dict[int, list] = collections.defaultdict(lambda: [0, 0.0, 0])
    for r in rows:
        br = by_round[r["round"]]
        br[0] += 1
        br[1] += r["team_value"] or 0
        br[2] += r["field_imp"] or 0
    head = f"贏 {w}、平 {t}、輸 {lo}（正常打完的 {len(nat)} 副）"
    if sc.kind == "IMP":
        team = (f"{head}；+{s(v for v in vals if v > 0):g}／{s(v for v in vals if v < 0):g}，"
                f"淨 {s(vals):+g} IMP")
    elif sc.kind == "BAM":
        team = f"{head}；共 {s(vals):g} 板分"
    else:
        team = f"依原始分差 {head}；計分方式未知，不換算"
    lines = [
        "| 項目 | 數字 |", "| --- | --- |",
        f"| 副數 | {len(rows)} |",
        f"| 團隊分數計法 | {sc.label}（{sc.evidence}） |",
        f"| 團隊 | {team} |",
        f"| 調整、輪空、缺桌 | {len(rows) - len(nat)} 副（不計入勝平負） |",
        f"| 本桌對場 | 淨 {s(fld):+d} IMP（ButlerP：{(b.boards, b.total) if b else '找不到'}） |",
        f"| 做莊 | {len(dec)} 副，對場 {s(r['field_imp'] for r in dec):+d} |",
        f"| 防守 | {len(dfn)} 副，對場 {s(r['field_imp'] for r in dfn):+d} |",
        f"| 全 Pass、調整、缺桌 | {len(other)} 副，對場 {s(r['field_imp'] for r in other):+d} |",
        f"| 團隊與本桌正負相反 | {sum(bool(r['opposite']) for r in rows)} 副 |",
        f"| 平牌且本桌對場絕對值 ≥ 5 | {sum(bool(r['flat_big']) for r in rows)} 副 |",
        "", f"| 圈 | 方向／房間 | 副數 | 團隊（{sc.unit or '未換算'}） | 本桌對場 |",
        "| ---: | --- | ---: | ---: | ---: |",
    ]
    for rnd in sorted(by_round):
        where = "、".join(f"{d}{'開' if rm == 'O' else '閉'}" for (rr, d, rm) in seats if rr == rnd)
        n, tv, f = by_round[rnd]
        team_col = sc.fmt(tv) if sc.unit else "—"
        lines.append(f"| {rnd} | {where} | {n} | {team_col} | {f:+d} |")
    return lines


def coverage_lines(ev: Event) -> list[str]:
    """Which sources were compared and which were not: "no difference" is only
    claimed for the first kind (plan reply C1)."""
    lines = ["## 核對了哪些來源", "",
             "| 來源 | 怎麼核 | 筆數 | 不一致 | 狀態 |", "| --- | --- | ---: | ---: | --- |"]
    for c in ev.coverage:
        state = ("尚未比對" if c.records is None else "只核所選的一對" if c.mismatches is None
                 else "無差異" if c.mismatches == 0 else "有差異")
        lines.append(f"| {c.source} | {c.method} | {'—' if c.records is None else c.records} | "
                     f"{'—' if c.mismatches is None else c.mismatches} | {state} |")
    lines += ["", "## 名單", ""]
    lines += ([f"- 已套用的更正：{f}" for f in ev.name_fixes] or ["- 已套用的更正：無"])
    lines += ([f"- {w}" for w in ev.name_warnings]
              or ["- 名單請確認：無（沒有人同一圈出現在兩對）"])
    return lines


def write_import(ev: Event, names: tuple[str, str], out: Path) -> list[dict[str, object]]:
    out.mkdir(parents=True, exist_ok=True)
    pbs = pair_boards(ev, names)
    rows = pair_rows(ev, pbs)
    _tsv(out / "pair-boards.tsv", rows)
    _tsv(out / "tables.tsv", table_rows(ev))
    st = collections.Counter(x.status for v in ev.ledgers.values() for x in v)
    probs = collections.Counter(p.split("：", 1)[1][:14] if "：" in p else p for p in ev.problems)
    md = [
        f"# {ev.name}：讀檔與檢查（P0）", "",
        f"- 來源：`{Path(ev.path).name}`",
        (f"- 隊頁 {len(ev.sheets)} 張、逐隊逐副 {sum(len(v) for v in ev.ledgers.values())} 筆"
         f"（{dict(st)}）；桌結果 {len(ev.tables)} 筆；R 頁 {len(ev.r_tables)} 筆"),
        f"- 檢查問題 {len(ev.problems)} 項" + (f"：{dict(probs.most_common(6))}" if probs else ""),
        "", *coverage_lines(ev),
        "", f"## {' '.join(names)}", "", *summary(ev, names, rows), "",
        "## 檢查問題（前 60 項）", "",
        *(f"- {p}" for p in ev.problems[:60]),
    ]
    (out / "check.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return rows
