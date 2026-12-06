"""AT-08 on the frozen 2026-12-04 spade 5332 data (private; plan R1-1).

Recomputes every NS score from the stored contract and the partial double-dummy
table with tcwsim.experiment.scoring, then checks the paired IMP mean against the
expected numbers kept in the private fixtures (not in this public file).
"""

from __future__ import annotations

import gzip
import json

import pytest

from tcwsim.dd.score import imps
from tcwsim.experiment import scoring as S
from tcwsim.report import records as R

pytestmark = pytest.mark.private


def _contract(key: str):
    # e.g. "N4S0": declarer, level, strain, doubled
    return key[0], int(key[1]), key[2], int(key[3])


def test_at08_spade_regression(private):
    exp = json.loads((private / "fixtures" / "expected.json").read_text(encoding="utf-8"))
    e = exp["AT08_spade_6_7_conservative_4S_vs_3S"]
    n = order = 0
    good = bad = 0.0
    recomputed = 0
    for f in e["files"]:
        with gzip.open(private / "fixtures" / f, "rt", encoding="utf-8") as fh:
            for line in fh:
                r = json.loads(line)
                if r["group"] != e["group"]:
                    continue
                m = r["models"][e["model"]]
                for v, vul in enumerate(R.VULS):
                    sc = {}
                    for arm in (e["cand"], e["base"]):
                        key = m[arm][v]
                        decl, lv, st, dbl = _contract(key)
                        s = S.ns_score(lv, st, dbl, decl, r["dd"], vul)
                        assert s == r["scores"][key][v]
                        recomputed += 1
                        sc[arm] = s
                    g = S.cell_d(sc[e["cand"]], sc[e["base"]])
                    w = imps(sc[e["cand"]]) - imps(sc[e["base"]])
                    n += 1
                    order += g != w
                    good += g
                    bad += w
    assert n == e["cells"]
    assert order == e["cells_order_matters"]
    assert good / n == e["mean_correct"]
    assert bad / n == e["mean_wrong"]
    assert recomputed == 2 * n
