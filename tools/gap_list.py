"""R3-7: gap list of the compared situation classes, same criteria for every system.

    .venv/Scripts/python tools/gap_list.py RUN_DIR CLASSES.json --out GAPS.md [--tsv-dir DIR]

RUN_DIR is a `tcwsim match` output folder; its definitions are read from the
paths in run.json and must still have the hashes the run recorded. CLASSES.json
maps each system to its classes, each a list of regular expressions on the
definition path, e.g. {"SMP": {"強平均牌": ["^(1NT|2NT)(/|$)"]}}.
The TSV files hold one row per gap with two empty columns for the reviewer.
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

from tcwsim.audit import core
from tcwsim.experiment.manifest import sha256_file
from tcwsim.match import gaps as G
from tcwsim.match import systems as MS


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run_dir")
    ap.add_argument("classes")
    ap.add_argument("--out", required=True)
    ap.add_argument("--tsv-dir")
    ap.add_argument("--top", type=int, default=10)
    a = ap.parse_args(argv)
    meta, boards = MS.load(a.run_dir)
    classes = G.load_classes(a.classes)
    docs = {}
    for s in classes:
        p = meta["paths"][s]
        if sha256_file(p) != meta["fingerprint"]["systems"][s]:
            print(f"{s}: {p} changed since the run; rerun the match first", file=sys.stderr)
            return 2
        docs[s] = core.load(p)
    text, rows = G.render(a.run_dir, boards, docs, classes, a.top)
    Path(a.out).write_text(text, encoding="utf-8")
    if a.tsv_dir:
        d = Path(a.tsv_dir)
        d.mkdir(parents=True, exist_ok=True)
        for s, rs in rows.items():
            safe = s.replace("/", "over")
            with (d / f"gaps-{safe}.tsv").open("w", encoding="utf-8", newline="") as fh:
                w = csv.writer(fh, delimiter="\t")
                w.writerow(G.TSV_HEAD)
                w.writerows(rs)
    print(f"wrote {a.out}" + (f" and {len(rows)} TSV files" if a.tsv_dir else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
