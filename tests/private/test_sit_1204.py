"""AT-11 (private, slow; plan R1-9): replay the frozen 2026-12-04 5332 study.

For every board of the frozen files (listed in the private case pack, ``sit_1204``),
every stored model (version, style,
layer) and every candidate first call, the situation pipeline in legacy mode must
reach the same contract in each vulnerability, and the NS score recomputed from the
stored (partial) double-dummy table must equal the stored score. The 20 boards whose
auctions were stored are compared call by call.
"""

from __future__ import annotations

import gzip
import json

import pytest

from tcwsim.engine.hand import VULS, parse_deal
from tcwsim.engine.system import DefinitionBidder
from tcwsim.experiment import run_sit as RS
from tcwsim.experiment.scoring import score_contract

pytestmark = [pytest.mark.private, pytest.mark.slow, pytest.mark.needs_bbdsl]
FILES = range(4)       # file i of ``sit_1204.files``; names stay in the case pack


def _key(c) -> str:
    return f"{c.declarer}{c.level}{c.strain}{c.doubled}"


@pytest.mark.parametrize("name", FILES)
def test_at11_replay(private, cases, name):
    c = cases["sit_1204"]
    assert len(c["files"]) == len(FILES)
    name = c["files"][name]
    major = "S" if c["spade_marker"] in name else "H"
    defs = {k: DefinitionBidder.load(private / f) for k, f in c["versions"].items()}
    boards = tables = paths = 0
    bad: list[str] = []
    with gzip.open(private / "fixtures" / "1204" / f"{name}.jsonl.gz", "rt",
                   encoding="utf-8") as fh:
        for line in fh:
            r = json.loads(line)
            boards += 1
            hands = parse_deal(r["pbn"])
            south = hands["S"]
            assert RS.useful_points(south) == r["points"]
            for ns in defs.values():
                ns.hcp_override = {south.pbn(): r["points"]}
            for model, policy in r["models"].items():
                version, style, layer_s = model.split("/")
                layer = "quiet" if layer_s == "1" else "contest"
                for first, keys in policy.items():
                    once = (RS.bid_situation(hands, defs[version], major, first, layer, "none",
                                             style, "legacy") if layer == "quiet" else None)
                    for i, vul in enumerate(VULS):
                        run = once or RS.bid_situation(hands, defs[version], major, first,
                                                       layer, vul, style, "legacy")
                        tables += 1
                        got = _key(run.contract)
                        wrong = got != keys[i] or \
                            score_contract(run.contract, r["dd"], vul) != r["scores"][keys[i]][i]
                        if wrong and len(bad) < 5:
                            bad.append(f"{r['pbn']} {model} {first} {vul}: {keys[i]} -> {got}")
                        stored = r["paths"].get(f"{model}/{first}/{vul}")
                        if stored is not None:
                            paths += 1
                            assert run.calls == stored, (r["pbn"], model, first, vul)
    assert not bad, "\n".join(bad)
    assert boards == c["boards_per_file"] and tables > 100_000 and paths > 0
