"""AT-05 second half through the pipeline (private, slow; plan R1-8): the 12/03 main
pool run by ``run_var`` in legacy mode with the first-response shortcut must give,
for every stored record, the same board value; every board the shortcut skips must
be one the 12/03 run did not store (it only ran divergent boards)."""

from __future__ import annotations

import json

import pytest

from tcwsim.engine.hand import parse_deal
from tcwsim.engine.system import DefinitionBidder
from tcwsim.experiment import run_var as RV
from tcwsim.report.records import fingerprint
from tests.private.cases import variant_path

pytestmark = [pytest.mark.private, pytest.mark.slow, pytest.mark.needs_bbdsl]


def test_pipeline_replays_1203_main(private, cases):
    base = DefinitionBidder.load(private / cases["definitions"]["tcw"])
    cands = {v: DefinitionBidder.load(variant_path(private, cases, v))
             for v in cases["var_1203"]["variants"]}
    pool = json.loads((private / "fixtures" / "1203" / "1203data-1M4M-pool-main.json")
                      .read_text(encoding="utf-8"))
    boards = []
    for row in pool["rows"]:
        south = parse_deal(row["pbn"])["S"]
        resp = base.intent(south, [f"1{row['M']}"])
        east = {s: "" if a == "Pass" else a for s, a in row["east"].items()}
        boards.append(RV.Board(row["index"], row["pbn"], row["M"], resp, east, row["div"],
                               row["dd"]))
    res = RV.run(boards, base, cands, layers=["quiet", "contest"], styles=["保守", "積極"],
                 mode="legacy", shortcut="first_response", n_natural=pool["deals"],
                 keep_tables=False)
    got = {(p.cand, p.layer, p.style, p.fingerprint): p for p in res.pairs}
    want = {}
    for i in range(6):
        shard = json.loads((private / "fixtures" / "1203" / f"1203data-1M4M-res-main-{i}.json")
                           .read_text(encoding="utf-8"))
        for key, recs in shard["boards"].items():
            v, setting = key.split("|")
            layer, style = setting.split("-")
            if layer == "L1" and style != "全部":
                continue                     # the per-style quiet subsets repeat L1-全部
            for r in recs:
                want[(v, "quiet" if layer == "L1" else "contest",
                      RV.ALL if layer == "L1" else style, r["pbn"])] = r
    checked = 0
    for (v, layer, style, pbn), r in want.items():
        p = got[(v, layer, style, fingerprint(pbn))]
        assert not p.tags["proven"], (v, layer, style, pbn)
        assert p.complete and p.d_mean == pytest.approx(r["d"]), (v, layer, style, pbn)
        assert [c.d for c in p.cells] == [x["imp"] for x in r["per"]]
        checked += 1
    stored = {(v, layer, style, fingerprint(pbn)) for (v, layer, style, pbn) in want}
    for k, p in got.items():
        if k not in stored:
            assert p.tags["proven"] or p.d_mean == 0, k
    assert checked == len(want) > 10_000
