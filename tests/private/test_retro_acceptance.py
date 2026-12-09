"""P0 acceptance of the post-event review on real workbooks (private).

Workbook paths, player names and expected numbers live in
``<private root>/retro/acceptance.json``; this file holds no real data.
"""

from __future__ import annotations

import collections
import json
from pathlib import Path

import pytest

from tests.conftest import private_root

pytestmark = pytest.mark.private

SPEC = private_root() / "retro" / "acceptance.json"


def _fixes():
    from tcwsim.retro.names import read_fixes

    path = private_root() / "retro" / "name-fixes.tsv"
    return read_fixes(path) if path.exists() else []


def _events():
    if not SPEC.exists():
        return []
    return json.loads(SPEC.read_text(encoding="utf-8"))["events"]


@pytest.fixture(scope="module", params=_events() or [None], ids=lambda e: e["id"] if e else "none")
def case(request):
    e = request.param
    if e is None:
        pytest.skip(f"no acceptance spec: {SPEC}")
    if not Path(e["workbook"]).exists():
        pytest.skip(f"workbook not found: {e['workbook']}")
    from tcwsim.retro.event import butler_of, load_event, pair_boards
    from tcwsim.retro.export import pair_rows

    ev = load_event(e["workbook"], _fixes())
    pbs = pair_boards(ev, tuple(e["pair"]))
    b = butler_of(ev, tuple(e["pair"]))
    exp = dict(e["expect"], butler_found=None if b is None else [b.boards, b.total])
    return exp, ev, pbs, pair_rows(ev, pbs)


def test_checks_and_boards(case):
    exp, ev, pbs, _ = case
    assert len(ev.problems) == exp["problems"], ev.problems[:5]
    assert len(pbs) == exp["boards"]
    assert sorted({(p.direction, p.room) for p in pbs}) == sorted(map(tuple, exp["seats"]))


def test_scoring(case):
    exp, ev, _, _ = case
    sc = ev.scoring
    assert [sc.kind, sc.win, sc.tie] == exp.get("scoring", ["IMP", 0, 0])


def test_team_and_field(case):
    exp, ev, pbs, rows = case
    sc = ev.scoring
    nat = [p.line.team_raw for p in pbs if p.line.status == "normal"]
    outs = [sc.outcome(r) for r in nat]
    team = [sc.value(r) for r in nat]
    t = exp["team"]
    assert (outs.count("贏"), outs.count("平"), outs.count("輸")) == (
        t["win"], t["draw"], t["loss"])
    assert (sum(x for x in team if x > 0), sum(x for x in team if x < 0), sum(team)) == (
        t["plus"], t["minus"], t["net"])
    assert sum(p.field_imp for p in pbs) == exp["field"]
    assert exp["butler_found"] == exp["butler"]
    dec = [p.field_imp for p in pbs if p.declared]
    dfn = [p.field_imp for p in pbs if p.declared is False]
    assert [len(dec), sum(dec)] == exp["declare"]
    assert [len(dfn), sum(dfn)] == exp["defend"]
    assert sum(bool(r["opposite"]) for r in rows) == exp["opposite"]
    flat = [[r["round"], r["board"], r["field_imp"]] for r in rows if r["flat_big"]]
    assert flat == exp["flat_big"]


def test_rounds(case):
    """Team score and own field per round; for the board-a-match event these are the
    round's printed VP and the header's pair total."""
    exp, ev, pbs, _ = case
    got = collections.defaultdict(lambda: [0, 0])
    for p in pbs:
        got[str(p.line.round)][0] += ev.scoring.value(p.line.team_raw) or 0
        got[str(p.line.round)][1] += p.field_imp
    assert dict(got) == exp["rounds"]


def test_field_distribution(case):
    exp, _, pbs, _ = case
    for f in exp.get("freq", []):
        x = next(p.line for p in pbs if (p.line.round, p.line.board) == (f["round"], f["board"]))
        counts = {r.text.split()[0]: n for r, _, n in x.freq_ns}
        assert {k: counts.get(k) for k in f["counts"]} == f["counts"]
        assert sum(n for _, _, n in x.freq_ns) == f["tables"]


def test_dd_sheet_is_partial(case):
    exp, _, pbs, rows = case
    for d in exp.get("dd", []):
        where = (d["round"], d["board"])
        i = next(i for i, p in enumerate(pbs) if (p.line.round, p.line.board) == where)
        assert pbs[i].line.src.deal.dd_sheet[d["seat"]] == d["sheet"]
        calc = dict(part.split(":") for part in rows[i]["dd_calc"].split())
        assert [int(v) for v in calc[d["seat"]].split(",")] == d["calc"]


def _board(pbs, rnd, board):
    return next(p for p in pbs if (p.line.round, p.line.board) == (rnd, board))


def test_same_contract(case):
    from tcwsim.retro.coach import same_contract

    exp, _, pbs, _ = case
    for e in exp.get("same_contract", []):
        sc = same_contract(_board(pbs, e["round"], e["board"]))
        assert (sc.scope, sc.tables, sc.baseline, sc.diff) == (
            e["scope"], e["tables"], e["baseline"], e["diff"])


def test_two_comparisons(case):
    from tcwsim.retro.coach import alternative

    exp, _, pbs, _ = case
    for e in exp.get("alternatives", []):
        a = alternative(_board(pbs, e["round"], e["board"]), e["text"])
        assert (a.direct_imp, a.team_change) == (e["direct"], e["team_change"])


@pytest.mark.slow
def test_two_hand_simulation(case):
    from tcwsim.retro.sim import order, simulate

    exp, _, pbs, _ = case
    for e in exp.get("sim", []):
        pb = _board(pbs, e["round"], e["board"])
        a = simulate(pb, e["n"], e["seed"])
        for st, dist in e["tricks"].items():
            assert {str(k): v for k, v in a.tricks[st].items()} == dist
        made = {r.contract: r.made for r in a.runs}
        assert {k: made[k] for k in e["made"]} == e["made"]
        assert order(simulate(pb, e["n"], e["seed"] + 1)) == order(a)


def test_coverage(case):
    exp, ev, _, _ = case
    got = {c.source: [c.records, c.mismatches] for c in ev.coverage}
    for source, want in exp.get("coverage", {}).items():
        assert got[source] == want, source


def _name_fix_cases():
    if not SPEC.exists():
        return []
    return json.loads(SPEC.read_text(encoding="utf-8")).get("name_fix_cases", [])


@pytest.mark.parametrize("c", _name_fix_cases() or [None],
                         ids=lambda c: c["id"] if c else "none")
def test_name_fix_reconciles_butler(c):
    """A confirmed correction brings the mistyped round back to the pair, and the
    pair's boards and field total then equal ButlerP."""
    if c is None:
        pytest.skip(f"no name-fix case in {SPEC}")
    if not Path(c["workbook"]).exists():
        pytest.skip(f"workbook not found: {c['workbook']}")
    from tcwsim.retro.event import butler_of, load_event, pair_boards

    pair = tuple(c["pair"])
    ev = load_event(c["workbook"], _fixes())
    pbs = pair_boards(ev, pair)
    b = butler_of(ev, pair)
    assert len(ev.name_fixes) == c["fixes"]
    assert [len(pbs), sum(p.field_imp or 0 for p in pbs)] == c["boards_field"]
    assert [b.boards, b.total] == c["boards_field"]
    before = load_event(c["workbook"])
    assert len(pair_boards(before, pair)) == c["boards_without_fix"]
    assert any(c["warning"] in w for w in before.name_warnings)
