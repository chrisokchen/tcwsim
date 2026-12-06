"""AT-05, first half (private, slow; plan R1-6): rebuild the frequency counts of an
earlier study with the new sampler: same seed, same number of deals, batches of
100,000.

O and the per-style opportunity counts come from the definition and the shared East
rule. The earlier study defined divergence by a hand rule per variant; the rules are
data in the private case pack (``freq_1203.variants``: points, shape, new call). The
new sampler asks each variant definition instead. Both are computed here: the rule
counts must equal the stored numbers, and the definition counts must equal the rule
counts (i.e. the variant files implement those rules).
"""

from __future__ import annotations

import json

import pytest

from tcwsim.engine.hand import Hand
from tcwsim.engine.system import DefinitionBidder
from tcwsim.experiment import freq as F
from tests.private.cases import variant_path

pytestmark = [pytest.mark.private, pytest.mark.slow, pytest.mark.needs_bbdsl]

MI = {"S": 0, "H": 1}


def _shapely(h: Hand, M: str) -> bool:
    """12/03 shape_class != 平均: a singleton/void or another 5+ suit."""
    lens = h.lengths()
    m = MI[M]
    return min(lens) <= 1 or max(lens[j] for j in range(4) if j != m) >= 5


def _norm(bid: str, M: str) -> str:
    return {f"4{M}": "4M", f"3{M}": "3M", f"2{M}": "2M"}.get(bid, bid)


def _rule(spec):
    lo, hi = spec["hcp"]

    def rule(south, M, resp):
        return (lo <= south.hcp <= hi and _shapely(south, M) == spec["shapely"]
                and _norm(resp, M) != spec["new"])
    return rule


def test_at05_rebuild_1203_counts(private, cases):
    rules = cases["freq_1203"]["variants"]
    old = json.loads((private / "fixtures" / "1203" / "1203data-1M4M-freq.json")
                     .read_text(encoding="utf-8"))
    exp = json.loads((private / "fixtures" / "expected.json").read_text(encoding="utf-8"))
    e = exp["AT05_freq_1203"]
    base = DefinitionBidder.load(private / cases["definitions"]["tcw"], cache=False)
    cands = {v: DefinitionBidder.load(variant_path(private, cases, v), cache=False)
             for v in rules}
    r = F.count(base, cands, old["deals"], old["seed"], batch=100_000,
                rules={v: _rule(s) for v, s in rules.items()})
    out = private / "fixtures" / "1205-freq-rebuild.json"
    out.write_text(json.dumps(r.to_json(), ensure_ascii=False), encoding="utf-8")

    # the six fixed numbers
    first = cases["freq_1203"]["fixed_variant"]       # the variant of the six numbers
    assert r.O == e["opp"]
    assert sum(r.opp_style["保守"].values()) == e["opp_conservative"]
    assert sum(r.opp_style["積極"].values()) == e["opp_aggressive"]
    assert r.rule_div[first][F.ALL] == e["div_B_all"]
    assert r.rule_div[first]["保守"] == e["div_B_conservative"]
    assert r.rule_div[first]["積極"] == e["div_B_aggressive"]
    # everything else the old file stored
    assert dict(r.opp) == old["opp"]
    assert {s: dict(c) for s, c in r.opp_style.items()} == old["opp_east_pass"]
    for v in rules:
        assert r.rule_div[v][F.ALL] == sum(old["div"][v].values())
        for s in ("保守", "積極"):
            assert r.rule_div[v][s] == old["div_east_pass"][s][v]
    # the variant definitions implement the rules
    for v in rules:
        assert r.D(v) == r.rule_div[v][F.ALL], v
        for s in ("保守", "積極"):
            assert r.D(v, s) == r.rule_div[v][s], (v, s)
