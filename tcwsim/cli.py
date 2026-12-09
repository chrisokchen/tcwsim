"""tcwsim command line.

    tcwsim convert <src_dir> <out_dir>   # .xls Hands sheets -> PBN / LIN + DDS cross-check
    tcwsim audit <definition.yaml>       # system health check (needs bbDsl)
    tcwsim audit <definition.yaml> --show SEED
    tcwsim match OUT_DIR NAME=PATH NAME=PATH ... -n N   # whole systems, format A (R3-3)
    tcwsim match OUT_DIR --report OUT.md | --show BOARD
    tcwsim retro WORKBOOK.xlsx OUT_DIR --pair NAME1,NAME2   # post-event review, import (P0)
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
    p = sub.add_parser("audit", help="system health check of a bbDsl definition")
    p.add_argument("definition", type=Path)
    p.add_argument("-n", type=int, default=5000, help="random deals (default 5000)")
    p.add_argument("--seed", type=int, default=1, help="first seed (default 1)")
    p.add_argument("--dealer", default="N", choices=list("NESW"))
    p.add_argument("--gold", type=Path, help="partnership answers to check (gold file)")
    p.add_argument("--out", type=Path, help="report .md (a .tsv of all overlaps goes beside it)")
    p.add_argument("--top", type=int, default=25, help="rows per table")
    p.add_argument("--reviewed", type=Path, help="overlaps already accepted by the partnership")
    p.add_argument("--show", type=int, metavar="SEED", help="replay one deal call by call")
    p.add_argument("--engine", default="bbdsl", choices=["bbdsl", "general"],
                   help="bbdsl: bbDsl simulator, one dealer; general: tcwsim engine, "
                        "dealer and vulnerability rotate (AUD-10)")
    p = sub.add_parser("match", help="whole-system comparison, uninterfered (format A)")
    p.add_argument("out", type=Path, help="folder of the run (shards, run.json)")
    p.add_argument("systems", nargs="*", help="NAME=PATH, two or more; omit to use the run")
    p.add_argument("-n", type=int, default=2000, help="boards (default 2000)")
    p.add_argument("--seed", type=int, default=20261206)
    p.add_argument("--shard", type=int, default=2000, help="boards per shard file")
    p.add_argument("--dd-cache", type=Path, help="double-dummy cache folder")
    p.add_argument("--report", type=Path, help="write the report (.md) after playing")
    p.add_argument("--show", type=int, metavar="BOARD", help="one board, every system")
    p = sub.add_parser("audit-diff", help="compare the health check of two definitions")
    p.add_argument("old", type=Path)
    p.add_argument("new", type=Path)
    p.add_argument("-n", type=int, default=5000, help="random deals (default 5000)")
    p.add_argument("--seed", type=int, default=1, help="first seed (default 1)")
    p.add_argument("--dealer", default="N", choices=list("NESW"))
    p.add_argument("--gold", type=Path, help="partnership answers to check on both")
    p.add_argument("--out", type=Path, help="report .md (printed when omitted)")
    p.add_argument("--top", type=int, default=30, help="rows per list")
    p = sub.add_parser("variants", help="build definition variants with a private generator")
    p.add_argument("src", type=Path, help="generator folder (holds the build script)")
    p.add_argument("out", type=Path, help="output folder, e.g. ccwLog/runs/<experiment>/defs")
    p.add_argument("--base-hash", required=True,
                   help="registered sha256 (12+ hex) of the baseline built with no switches")
    p.add_argument("--variant", action="append", default=[], metavar="NAME:K=V[,K=V]",
                   help="one variant, e.g. tight:TCW_ACCEPT=tight (repeatable)")
    p.add_argument("--script", default="build.py")
    p.add_argument("--out-var", default="TCW_OUT", help="switch that sets the output path")
    p.add_argument("--env-prefix", default="TCW_",
                   help="inherited switches with this prefix are cleared")
    p = sub.add_parser("show", help="one board of a saved variant run, call by call")
    p.add_argument("results", type=Path, help="folder written by the variant pipeline")
    p.add_argument("board")
    p.add_argument("--cand", required=True)
    p.add_argument("--layer", default="contest", choices=["quiet", "contest"])
    p.add_argument("--style", default="保守")
    p = sub.add_parser("run-var", help="run one stage of a variant study from its spec")
    p.add_argument("spec", type=Path)
    p.add_argument("--stage", default="pilot", choices=["pilot", "main", "holdout"])
    p.add_argument("--runs", type=Path, help="runs folder (default: <private root>/runs)")
    p = sub.add_parser("replay-pack", help="isolated replay of a reproduction pack")
    p.add_argument("pack", type=Path)
    p.add_argument("dest", type=Path, help="new folder (removed first if it exists)")
    p.add_argument("--stage", default="pilot", choices=["pilot", "main", "holdout"])
    p = sub.add_parser("retro", help="post-event review: read a team-event workbook (.xlsx)")
    p.add_argument("workbook", type=Path)
    p.add_argument("out", type=Path, help="private output folder, e.g. ccwLog/retro/<event>")
    p.add_argument("--pair", required=True, help="two player names, comma separated")
    p.add_argument("--pack", action="store_true", help="also write the player pack (P1)")
    p.add_argument("--pick", default="",
                   help="question boards ROUND-BOARD[:reason],... (coach's choice; a board "
                        "outside the score candidates needs a reason)")
    p.add_argument("--extra", default="", help="boards to record only, ROUND-BOARD,...")
    p.add_argument("--name-fixes", type=Path, default=None,
                   help="confirmed name corrections (TSV); default OUT/../name-fixes.tsv")
    p.add_argument("--docx", action="store_true",
                   help="also write printable Word copies of the answer sheets (needs pandoc)")
    p.add_argument("--sim", type=int, default=0, metavar="N",
                   help="two-hand simulation with N samples on boards we declared (P3)")
    args = parser.parse_args(argv)
    if args.cmd == "retro":
        from tcwsim.retro.event import load_event
        from tcwsim.retro.export import write_import

        names = tuple(n.strip() for n in args.pair.split(","))
        if len(names) != 2:
            print("錯誤：--pair 要兩個名字，以逗號分開", file=sys.stderr)
            return 1
        from tcwsim.retro.names import read_fixes

        fix_path = args.name_fixes or args.out.parent / "name-fixes.tsv"
        fixes = read_fixes(fix_path) if fix_path.exists() else []
        ev = load_event(args.workbook, fixes)
        rows = write_import(ev, names, args.out)
        for f in ev.name_fixes:
            print(f"名單更正：{f}")
        print(f"{ev.name}：{len(rows)} 副，檢查問題 {len(ev.problems)} 項 → {args.out}")
        if args.pack and rows:
            from tcwsim.retro.event import pair_boards
            from tcwsim.retro.export import summary
            from tcwsim.retro.pack import candidates, choose, parse_picks, write_pack

            pbs = pair_boards(ev, names)
            try:
                picks = choose(candidates(pbs, ev.scoring), parse_picks(args.pick), pbs)
            except ValueError as e:
                print(f"錯誤：{e}", file=sys.stderr)
                return 1
            extras = [pb for want, _ in parse_picks(args.extra) for pb in pbs
                      if (pb.line.round, pb.line.board) == want]
            seat_of = {}
            seats = args.out / "seats.tsv"  # round <TAB> name <TAB> seat (N/E/S/W)
            if seats.exists():
                from tcwsim.retro.pack import SeatError, read_seats

                rounds = {pb.line.round: pb.direction for pb in pbs}
                try:
                    seat_of = read_seats(seats, names, rounds)
                except SeatError as e:
                    print(f"錯誤：{e}", file=sys.stderr)
                    return 1
            files = write_pack(ev, names, pbs, summary(ev, names, rows), picks, extras,
                               args.out / "pack", seat_of, docx=args.docx)
            saved = [f for f in files if "答卷" in f.parts]
            for f in saved:
                print(f"注意：題本被改過，已先存到 {f}")
            books = sorted({f.parent.name for f in files if f.parent.name.startswith("題本-v")})
            print(f"選手包（{'、'.join(books)}）→ {args.out / 'pack'}")
            from tcwsim.retro.coach_book import write_coach_book

            book = write_coach_book(ev, names, pbs, picks, extras, args.out, sim_n=args.sim)
            print(f"教練解答本 → {book}")
        return 0 if rows else 1
    if args.cmd == "replay-pack":
        from tcwsim.experiment import study

        return 1 if study.replay(args.pack, args.dest, args.stage) else 0
    if args.cmd == "run-var":
        from tcwsim.experiment import study
        from tcwsim.experiment.spec import SpecError

        try:
            study.run_stage(args.spec, args.stage, args.runs)
        except (study.StudyError, SpecError) as e:
            print(f"錯誤：{e}", file=sys.stderr)
            return 1
        return 0
    if args.cmd == "show":
        from tcwsim.experiment import run_var

        res, _ = run_var.load(args.results)
        style = run_var.ALL if args.layer == "quiet" else args.style
        print(run_var.show(res, args.board, args.cand, args.layer, style))
        return 0
    if args.cmd == "convert":
        return convert(args.src, args.out)
    if args.cmd == "audit":
        return audit(args)
    if args.cmd == "audit-diff":
        return audit_diff(args)
    if args.cmd == "match":
        return match(args)
    if args.cmd == "variants":
        return variants(args)
    return 2


def match(args: argparse.Namespace) -> int:
    import json

    from tcwsim.match import report as MR
    from tcwsim.match import systems as MS

    if args.show is not None or (args.report and not args.systems):
        meta, boards = MS.load(args.out)
        if args.show is not None:
            print(MR.show(meta, boards[args.show]))
            return 0
    else:
        if args.systems:
            systems = dict(s.split("=", 1) for s in args.systems)
        else:
            systems = json.loads((args.out / "run.json").read_text(encoding="utf-8"))["paths"]
        spec = MS.MatchSpec(systems, args.n, args.seed, args.shard)
        t0 = time.time()

        def tick(k: int, done: int) -> None:
            print(f"  分片 {k}：{done:,}／{args.n:,} 副（{time.time() - t0:.0f} 秒）", flush=True)
        try:
            MS.run(spec, args.out, args.dd_cache, progress=tick)
        except MS.FingerprintMismatch as e:
            print(f"錯誤：{e}", file=sys.stderr)
            return 1
        meta, boards = MS.load(args.out)
    if args.report:
        text = MR.build(meta, boards, args.out)
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(text, encoding="utf-8")
        print(text.split("## 抬頭")[0])
        print(f"報告：{args.report}")
    return 0


def audit_diff(args: argparse.Namespace) -> int:
    from tcwsim.audit import diff

    t0 = time.time()
    d = diff.compare(args.old, args.new, args.n, args.seed, args.dealer, args.gold)
    text = diff.render(d, args.top)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
        print(f"報告：{args.out}（{time.time() - t0:.0f} 秒）")
    print(text.split("## 1.")[0])
    return 0


def variants(args: argparse.Namespace) -> int:
    from tcwsim.experiment import variants as V

    try:
        specs = dict(V.parse_variant(x) for x in args.variant)
        built = V.build(args.src, args.out, specs, base_hash=args.base_hash, script=args.script,
                        out_var=args.out_var, env_prefix=args.env_prefix)
    except V.VariantError as e:
        print(f"錯誤：{e}", file=sys.stderr)
        return 1
    for b in built:
        sw = ",".join(f"{k}={v}" for k, v in b.env.items()) or "（無開關）"
        print(f"{b.name:12} {b.sha256[:12]}  {sw}")
    print(f"清單：{Path(args.out) / 'variants.json'}")
    return 0


def audit(args: argparse.Namespace) -> int:
    from tcwsim.audit import core, gold, report

    if args.show is not None:
        print(report.show(core.load(args.definition), args.show, args.dealer, args.engine))
        return 0
    t0 = time.time()
    doc, summary = core.run(args.definition, args.n, args.seed, args.dealer, progress=True,
                            engine=args.engine)
    golds = gold.check(doc, args.gold) if args.gold else None
    text = report.render(summary, doc, golds, args.top, report.load_reviewed(args.reviewed))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
        args.out.with_suffix(".tsv").write_text(report.pairs_tsv(summary), encoding="utf-8")
        print(f"報告：{args.out}（{time.time() - t0:.0f} 秒）")
    else:
        print(text)
    head = text.split("## 1.")[0]
    print(head if args.out else "")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
