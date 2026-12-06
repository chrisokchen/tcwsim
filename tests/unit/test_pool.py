"""Board pool, double-dummy cache and resume (plan R1-7) on the toy definition."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

pytest.importorskip("bbdsl")

from tcwsim.engine.system import DefinitionBidder
from tcwsim.experiment import freq as F
from tcwsim.experiment import pool as PL
from tests.unit.test_situation_engine import TOY


class Crash(Exception):
    pass


@pytest.fixture(scope="module")
def defs(tmp_path_factory):
    t = TOY.read_text(encoding="utf-8").replace("hand: {hcp: {max: 9}", "hand: {hcp: {max: 7}")
    p = tmp_path_factory.mktemp("pool") / "c.bbdsl.yaml"
    p.write_text(t, encoding="utf-8")
    return DefinitionBidder.load(TOY, cache=False), {"C": DefinitionBidder.load(p, cache=False)}


COND = PL.Condition(deals=8000, seed=5, batch=2000, support=4, styles=["保守", "積極"],
                    base="toy", candidates={"C": "c"}, opponents="after_1M-v0.1")


def _reference(defs):
    base, cands = defs
    return F.count(base, cands, COND.deals, COND.seed, batch=COND.batch).boards


def _build(folder, defs, hook=None, cond=COND):
    p = PL.Pool(folder, cond)
    p.build(*defs, hook=hook)
    return p


def test_uninterrupted_equals_freq_count(tmp_path, defs):
    p = _build(tmp_path / "p", defs)
    assert p.result().boards == _reference(defs)
    assert len(p.rows()) == len(_reference(defs)["O"][F.ALL]) > 50


@pytest.mark.parametrize("stage", ["written", "renamed"])
def test_resume_after_crash(tmp_path, defs, stage):
    def hook(s, k):
        if (s, k) == (stage, 2):
            raise Crash
    with pytest.raises(Crash):
        _build(tmp_path / "p", defs, hook)
    left = sorted(x.name for x in (tmp_path / "p" / "batches").iterdir())
    assert ("00002.tmp" in left) == (stage == "written")
    assert ("00002.jsonl" in left) == (stage == "renamed")
    with pytest.raises(PL.PoolMismatch, match="未完成"):
        PL.Pool(tmp_path / "p", COND).rows()
    p = _build(tmp_path / "p", defs)
    assert any(("暫存" if stage == "written" else "未登記") in n for n in p.notes)
    assert p.result().boards == _reference(defs)
    assert sorted(int(x) for x in (tmp_path / "p" / "done.txt").read_text().split()) == [0, 1, 2, 3]


def test_other_condition_refused(tmp_path, defs):
    _build(tmp_path / "p", defs)
    with pytest.raises(PL.PoolMismatch, match="support"):
        _build(tmp_path / "p", defs, cond=replace(COND, support=3))
    with pytest.raises(PL.PoolMismatch, match="opponents"):
        _build(tmp_path / "p", defs, cond=replace(COND, opponents="after_1M-v0.2"))


class FakeSolver:
    def __init__(self):
        self.calls = 0

    def __call__(self, pbns):
        self.calls += len(pbns)
        return [{s: {x: 7 for x in "CDHSN"} for s in "NESW"} for _ in pbns]


def test_dd_cache_reused_when_opponents_change(tmp_path, defs):
    solve = FakeSolver()
    cache = PL.DDCache.open(tmp_path / "dd", version="test")
    p1 = _build(tmp_path / "a", defs)
    cache.ensure([r.pbn for r in p1.rows()], solve)
    first = solve.calls
    assert first == len(p1.rows())
    # new opponent rules: a new pool folder, the same deals, nothing solved again
    p2 = _build(tmp_path / "b", defs, cond=replace(COND, opponents="after_1M-v0.2"))
    again = PL.DDCache.open(tmp_path / "dd", version="test")
    tables = again.ensure([r.pbn for r in p2.rows()], solve)
    assert solve.calls == first and all(PL.complete(t) for t in tables.values())


def test_dd_cache_partial_and_torn(tmp_path):
    pbn = "N:AKJ32.Q9.A95.Q83 T7.J8742.Q87.AK5 Q954.AK3.KJ2.J42 86.T65.T643.T976"
    other = "N:T7.J8742.Q87.AK5 AKJ32.Q9.A95.Q83 86.T65.T643.T976 Q954.AK3.KJ2.J42"
    cache = PL.DDCache.open(tmp_path, version="test")
    assert cache.import_tables([(pbn, {"N": {"S": 10}})], "1204") == 1
    assert cache.get(pbn) is None                     # partial: not usable as a table
    solve = FakeSolver()
    cache.ensure([pbn], solve)
    assert solve.calls == 1 and PL.complete(cache.get(pbn))
    with cache.path.open("a", encoding="utf-8") as fh:
        fh.write('{"fp": "torn", "dd": {"N": ')       # an append cut short
    again = PL.DDCache.open(tmp_path, version="test")
    assert again.torn == 1 and PL.complete(again.get(pbn)) and again.get(other) is None
    # the same deal written from another seat order has the same fingerprint
    same = "E:T7.J8742.Q87.AK5 Q954.AK3.KJ2.J42 86.T65.T643.T976 AKJ32.Q9.A95.Q83"
    assert PL.complete(again.get(same))


def test_real_solver_small(tmp_path):
    pytest.importorskip("endplay")
    pbn = "N:AKJ32.Q9.A95.Q83 T7.J8742.Q87.AK5 Q954.AK3.KJ2.J42 86.T65.T643.T976"
    cache = PL.DDCache.open(tmp_path)
    t = cache.ensure([pbn])[pbn]
    assert PL.complete(t) and t["N"]["S"] == t["S"]["S"] and 0 <= t["N"]["S"] <= 13
    line = json.loads(cache.path.read_text(encoding="utf-8").splitlines()[0])
    assert line["endplay"] == PL.endplay_version() != "none"


def test_dd_cache_keeps_solved_chunks_after_a_crash(tmp_path, defs):
    """Solved in chunks, each written at once: a crash in the third chunk keeps two."""
    pbns = [r.pbn for r in _build(tmp_path / "p", defs).rows()][:50]
    inner = FakeSolver()
    seen = []

    def solver(part):
        seen.append(len(part))
        if len(seen) == 3:
            raise Crash
        return inner(part)

    cache = PL.DDCache.open(tmp_path / "dd", version="test")
    with pytest.raises(Crash):
        cache.ensure(pbns, solver, chunk=10)
    again = PL.DDCache.open(tmp_path / "dd", version="test")
    kept = [p for p in pbns if again.get(p) is not None]
    assert kept == pbns[:20] and again.torn == 0
    resumed = FakeSolver()
    again.ensure(pbns, resumed, chunk=10)
    assert resumed.calls == 30                       # only the unsolved deals
