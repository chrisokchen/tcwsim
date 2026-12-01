"""tcwsim command line.

    tcwsim convert <src_dir> <out_dir>   # .xls Hands sheets -> PBN / LIN + DDS cross-check
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from collections import Counter
from pathlib import Path

from tcwsim.dd.solver import dd_tables
from tcwsim.io.writers import lin_line, pbn_file, pbn_game
from tcwsim.io.xls_hands import DD_STRAINS, BoardRecord, check_marks, read_workbook


def _date_from_name(name: str) -> str:
    m = re.search(r"(20\d\d)", name)
    if m:
        year = int(m.group(1))
    else:
        m = re.match(r"(1\d\d)年", name)
        year = int(m.group(1)) + 1911 if m else 0
    return f"{year}.??.??" if year else "????.??.??"


def _safe(name: str) -> str:
    return re.sub(r'[\\/:*?"<>|\s]+', "_", name).strip("_")


def convert(src: Path, out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    log: list[str] = []
    stats: Counter[str] = Counter()
    unique: dict[str, BoardRecord] = {}
    per_event: dict[str, list[BoardRecord]] = {}
    no_hands: list[str] = []
    problem_rows: list[str] = []
    mark_rows: list[str] = []

    for path in sorted(src.glob("*.xls")):
        records = read_workbook(path)
        if not records:
            no_hands.append(path.name)
            continue
        stats["files"] += 1
        for rec in records:
            stats["slots"] += 1
            if rec.is_empty:
                stats["empty"] += 1
                continue
            if rec.problems:
                stats["invalid"] += 1
                problem_rows.append(f"| {rec.source} | {rec.board} | {'；'.join(rec.problems)} |")
                continue
            for p in rec.repairs:
                stats["repaired"] += 1
                problem_rows.append(f"| {rec.source} | {rec.board} | {p}（已納入） |")
            for p in check_marks(rec):
                stats["mark_mismatch"] += 1
                mark_rows.append(f"| {rec.source} | {rec.board} | {p} |")
            stats["valid"] += 1
            per_event.setdefault(path.stem, []).append(rec)
            unique.setdefault(rec.key(), rec)

    keys = list(unique)
    t0 = time.time()
    tables = dict(zip(keys, dd_tables(keys)))
    dd_seconds = time.time() - t0

    # cross-check the sheet's partial DD table against DDS
    agree = disagree = omitted = absent_ok = 0
    dd_rows: list[str] = []
    for key, rec in unique.items():
        for seat, values in rec.dd_sheet.items():
            for strain, shown in zip(DD_STRAINS, values):
                level = tables[key][seat][strain] - 6
                if shown is None:
                    if level >= 1:
                        omitted += 1
                    else:
                        absent_ok += 1
                elif shown == level:
                    agree += 1
                else:
                    disagree += 1
                    dd_rows.append(f"| {rec.source} | {rec.board} | {seat}{strain} | "
                                   f"表 {shown} | DDS {level} |")

    # outputs
    all_games, lin_lines = [], []
    for event, recs in per_event.items():
        games = [
            pbn_game(event=event, date=_date_from_name(event), board=r.board, deal=r.pbn_deal(),
                     dd_table=tables[r.key()])
            for r in recs
        ]
        (out / f"{_safe(event)}.pbn").write_text(pbn_file(games), encoding="utf-8")
    for idx, (key, rec) in enumerate(unique.items(), start=1):
        all_games.append(pbn_game(event=Path(rec.source).stem, date=_date_from_name(rec.source),
                                  board=rec.board, deal=key, dd_table=tables[key],
                                  note=f"unique #{idx}; source board {rec.board}"))
        lin_lines.append(lin_line(rec.board, key))
    (out / "mpAll-unique.pbn").write_text(pbn_file(all_games), encoding="utf-8")
    (out / "mpAll-unique.lin").write_text("\n".join(lin_lines) + "\n", encoding="utf-8")

    shown_total = agree + disagree
    log += [
        "# mpAll 轉檔紀錄",
        "",
        f"- 來源：`{src}`",
        f"- 讀到牌的檔案：{stats['files']}；沒有 Hands 工作表或表內無牌的：{len(no_hands)}",
        (f"- 板位 {stats['slots']}；空白 {stats['empty']}；無法修復而排除 {stats['invalid']}；"
         f"自動補全 {stats['repaired']}；合法 {stats['valid']}；**不重複 {len(unique)} 副**"),
        f"- 發牌者／身價標記與板號推算不符：{stats['mark_mismatch']} 項",
        f"- DDS：{len(unique)} 副完整結果表，耗時 {dd_seconds:.1f} 秒",
        (f"- Excel 雙明手表交叉驗證：有填數字的格子 {shown_total} 格，一致 {agree}、"
         f"不一致 **{disagree}**；`~` 格中 DDS 做不成一線者 {absent_ok}、"
         f"可成但表上省略者 {omitted}"),
        "",
        "## 格式異常與自動補全的板",
        "",
        "| 檔案 | 板號 | 問題 |",
        "| --- | --- | --- |",
        *(problem_rows or ["| — | — | 無 |"]),
        "",
        "## 發牌者／身價標記不符",
        "",
        "| 檔案 | 板號 | 說明 |",
        "| --- | --- | --- |",
        *(mark_rows or ["| — | — | 無 |"]),
        "",
        "## 雙明手不一致",
        "",
        "| 檔案 | 板號 | 主打與花色 | Excel | DDS |",
        "| --- | --- | --- | --- | --- |",
        *(dd_rows or ["| — | — | — | — | 無 |"]),
        "",
        "## 沒有 Hands 工作表的檔案",
        "",
        *(f"- {n}" for n in no_hands),
        "",
    ]
    (out / "convert-log.md").write_text("\n".join(log), encoding="utf-8")
    print("\n".join(log[:9]))
    return 0 if disagree == 0 else 1


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="tcwsim")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("convert", help="convert .xls Hands sheets to PBN/LIN")
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    args = parser.parse_args(argv)
    if args.cmd == "convert":
        return convert(args.src, args.out)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
