"""Legacy replay of the frozen 2026-12-03 1M-4M results (private, slow; plan R1-5).

The new situation engine in legacy mode must give, for every table of all 18 result
shards, the same calls, the same contract, the same NS score (recomputed from the
pool's double-dummy table) and the same IMP as the 12/03 run. Shard kinds, variants
and which kind uses the suffixed definitions come from the private case pack
(``replay_1203``).

Run: pytest -m "private and slow" tests/private/test_replay_1203.py
"""

from __future__ import annotations

import json

import pytest

from tcwsim.dd.score import imps
from tcwsim.engine import situation as S
from tcwsim.engine.hand import parse_deal
from tcwsim.engine.system import DefinitionBidder
from tcwsim.experiment.scoring import score_contract
from tests.private.cases import variant_path

pytestmark = [pytest.mark.private, pytest.mark.slow, pytest.mark.needs_bbdsl]

SHARDS = [f"{kind}-{i}" for kind in ("main", "holdout", "wide") for i in range(6)]
_BIDDERS: dict[str, dict[str, DefinitionBidder]] = {}
_DD: dict[str, dict] = {}


def _bidders(private, cases, wide: bool) -> dict[str, DefinitionBidder]:
    c = cases["replay_1203"]
    sfx = cases["definitions"]["wide_suffix"] if wide else ""
    if sfx not in _BIDDERS:
        a = (variant_path(private, cases, c["base_arm"], sfx) if wide
             else private / cases["definitions"]["tcw"])
        b = {c["base_arm"]: DefinitionBidder.load(a)}
        for v in c["variants"]:
            b[v] = DefinitionBidder.load(variant_path(private, cases, v, sfx))
        _BIDDERS[sfx] = b
    return _BIDDERS[sfx]


def _dd(private) -> dict:
    if not _DD:
        for p in ("main", "holdout"):
            f = private / "fixtures" / "1203" / f"1203data-1M4M-pool-{p}.json"
            for row in json.loads(f.read_text(encoding="utf-8"))["rows"]:
                _DD[row["pbn"]] = row["dd"]
    return _DD


def _contract(c) -> str:
    return str(c) if c else "流局"


@pytest.mark.parametrize("shard", SHARDS)
def test_legacy_replay(private, cases, shard):
    f = private / "fixtures" / "1203" / f"1203data-1M4M-res-{shard}.json"
    data = json.loads(f.read_text(encoding="utf-8"))
    c = cases["replay_1203"]
    assert sum(c["shards"].values()) == len(SHARDS)
    bid = _bidders(private, cases, shard.startswith(c["wide_kind"]))
    base = c["base_arm"]
    dds = _dd(private)
    tables = 0
    diffs: list[str] = []
    for key, recs in data["boards"].items():
        v, setting = key.split("|")
        layer = int(setting[1])
        style = setting.split("-")[1]
        st = "保守" if style == "全部" else style
        for r in recs:
            hands = parse_deal(r["pbn"])
            dd = dds[r["pbn"]]
            for x in r["per"]:
                vul = x["vul"]
                bv = vul if layer == 2 else "none"
                ra = S.bid_board(hands, bid[base], layer, bv, st)
                rv = S.bid_board(hands, bid[v], layer, bv, st)
                sa = score_contract(ra.contract, dd, vul)
                sv = score_contract(rv.contract, dd, vul)
                got = (" ".join(ra.calls), " ".join(rv.calls), _contract(ra.contract),
                       _contract(rv.contract), sa, sv, imps(sv - sa))
                want = (x["a"], x["v"], x["ca"], x["cv"], x["sa"], x["sv"], x["imp"])
                tables += 1
                if got != want and len(diffs) < 5:
                    diffs.append(f"{key} {r['pbn']} {vul}: {want} -> {got}")
    assert tables > 0
    assert not diffs, "\n".join(diffs)
