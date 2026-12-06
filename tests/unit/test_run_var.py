"""Variant pipeline (plan R1-8): AT-09 full run vs shortcut on four kinds of candidate.

  first    first response differs (pre-empt only up to 7 points)
  cont     same first response, different continuation (2NT then 3NT, not 4M)
  same     identical definition
  meaning  same calls, one public meaning reworded

The shortcut must give, board by board, the same value as the full run; for
``meaning`` it must refuse to skip the changed subtree (and the values are zero).
"""

from __future__ import annotations

import hashlib

import pytest

pytest.importorskip("bbdsl")

from tcwsim.engine.system import DefinitionBidder
from tcwsim.experiment import freq as F
from tcwsim.experiment import run_var as RV
from tests.unit.test_situation_engine import TOY

N, SEED, BATCH = 20_000, 21, 10_000
LAYERS, STYLES = ["quiet", "contest"], ["保守", "積極"]


def _cont_3nt(t: str) -> str:
    a = t.index("# >>> cont-S")
    b = t.index("# <<< cont-S")
    return t[:a] + t[a:b].replace("- bid: 4S", "- bid: 3NT") + t[b:]


EDITS = {
    "first": lambda t: t.replace("hand: {hcp: {max: 9}", "hand: {hcp: {max: 7}"),
    "cont": _cont_3nt,
    "same": lambda t: t,
    "meaning": lambda t: t.replace("description: {zh-TW: 要打}", "description: {zh-TW: 停在成局}"),
}


def fake_dd(pbn: str) -> dict:
    h = hashlib.sha256(pbn.encode()).digest()
    dd = {}
    for i, strain in enumerate("CDHSN"):
        ns = 4 + h[i] % 9
        dd.setdefault("N", {})[strain] = dd.setdefault("S", {})[strain] = ns
        dd.setdefault("E", {})[strain] = dd.setdefault("W", {})[strain] = 13 - ns
    return dd


@pytest.fixture(scope="module")
def setup(tmp_path_factory):
    d = tmp_path_factory.mktemp("var")
    text = TOY.read_text(encoding="utf-8")
    cands = {}
    for name, edit in EDITS.items():
        p = d / f"{name}.bbdsl.yaml"
        p.write_text(edit(text), encoding="utf-8")
        cands[name] = DefinitionBidder.load(p)
    base = DefinitionBidder.load(TOY)
    fr = F.count(base, cands, N, SEED, batch=BATCH)
    rows = []
    import numpy as np

    from tcwsim.deal.dealer import make_batch
    rng = np.random.default_rng(SEED)
    for k in range(N // BATCH):
        rows += F.scan(make_batch(rng, BATCH), k * BATCH, base, cands)
    assert [r.board for r in rows] == fr.boards["O"][F.ALL]
    boards = [RV.Board.from_row(r, fake_dd(r.pbn)) for r in rows]
    full = RV.run(boards, base, cands, layers=LAYERS, styles=STYLES, n_natural=N)
    fast = RV.run(boards, base, cands, layers=LAYERS, styles=STYLES, n_natural=N,
                  shortcut="first_response")
    return base, cands, boards, full, fast


def _by_board(res, cand, layer, style):
    return {p.board_id: p.d_mean for p in res.pairs if (p.cand, p.layer, p.style) ==
            (cand, layer, style)}


def _cells():
    for c in EDITS:
        for layer in LAYERS:
            for style in ([RV.ALL] if layer == "quiet" else STYLES):
                yield c, layer, style


def test_shortcut_equals_full_run(setup):
    *_, full, fast = setup
    for key in _cells():
        f, s = _by_board(full, *key), _by_board(fast, *key)
        zeros = {str(b) for b in fast.zeros[key]}
        assert set(f) == set(s) and zeros <= set(s), key
        assert all(f[b] == s[b] for b in s), key           # None (unscorable) included
        assert all(f[b] in (0, None) for b in zeros), key  # skipped: 0, or unscorable as in full
        assert sum(f[b] is None for b in zeros) == sum(s[b] is None for b in zeros)
        assert full.cells[key].O == fast.cells[key].O == len(f)
        vf, _ = full.values(*key)
        vs, _ = fast.values(*key)
        assert sorted(vf) == sorted(vs) and sum(vf) == sum(vs)
        a, b = full.per24(*key), fast.per24(*key)
        assert a.est == pytest.approx(b.est)


def test_four_kinds(setup):
    _, _, boards, full, fast = setup
    for layer in LAYERS:
        style = RV.ALL if layer == "quiet" else "保守"
        # 3. identical: everything proven zero, nothing run
        same = fast.cells[("same", layer, style)]
        assert same.proven_zero == same.O > 100 and same.run == 0
        # 1. first response differs: every divergent board is run
        first = fast.cells[("first", layer, style)]
        div = [b for b in boards if "first" in b.div and (style == RV.ALL or not b.east[style])]
        assert first.run >= len(div) > 0 and first.first_diff >= len(div)
        # 2. same first response, other continuation: the 2NT boards are run, not skipped
        cont = fast.cells[("cont", layer, style)]
        here = [b for b in boards if b.resp == "2NT" and (style == RV.ALL or not b.east[style])]
        spades = [b for b in here if b.M == "S"]            # only 1S-2NT was changed
        assert not any("cont" in b.div for b in boards)
        assert cont.run == len(spades) > 0 and cont.first_diff > 0
        # 4. only a meaning changed (under both majors): run, not skipped; nothing differs
        mean = fast.cells[("meaning", layer, style)]
        assert mean.run == len(here) > len(spades) and mean.first_diff == 0
        assert all(v in (0, None) for v in _by_board(fast, "meaning", layer, style).values())
    assert any(v for v in _by_board(full, "cont", "quiet", RV.ALL).values())


def test_hooks_refuse_shortcut(setup):
    base, cands, boards, *_ = setup

    class Nothing:
        def after_prefix(self, pub): ...
        def before(self, pub, seat, me, mem): return None
        def after(self, pub, seat, me, mem, call): return call

    r = RV.run(boards[:30], base, {"same": cands["same"]}, layers=["quiet"], styles=STYLES,
               shortcut="first_response", hooks=Nothing())
    assert r.notes and "加速被拒" in r.notes[0]
    assert r.cells[("same", "quiet", RV.ALL)].proven_zero == 0


def test_minimal_report(setup):
    *_, full, _ = setup
    text = RV.report(full, list(EDITS), LAYERS, STYLES, "toy")
    assert "## 主表" in text and "| first | contest | 保守 |" in text
    assert "牌號" in text and "基準叫序" in text


def test_save_load_show(setup, tmp_path):
    *_, full, _ = setup
    RV.save(full, tmp_path / "r", list(EDITS), LAYERS, STYLES, "toy")
    res, _ = RV.load(tmp_path / "r")
    assert len(res.pairs) == len(full.pairs) and len(res.tables) == len(full.tables)
    key = ("cont", "contest", "保守")
    assert res.cells[key] == full.cells[key]
    assert res.per24(*key).est == pytest.approx(full.per24(*key).est)
    p = next(p for p in res.pairs if (p.cand, p.layer, p.style) == key and p.d_mean)
    text = RV.show(res, p.board_id, "cont", "contest", "保守")
    assert p.tags["M"] == "S"                  # only 1S-2NT was changed in "cont"
    assert "| 1 | N | 1S |" in text and text.startswith("# 牌號")
    from tcwsim.cli import main
    assert main(["show", str(tmp_path / "r"), p.board_id, "--cand", "cont"]) == 0


def test_general_engine_gives_the_same_quiet_layer(setup):
    """R2-8: the quiet layer bid by the general uninterfered engine equals the
    situation engine's, board by board, where the definition has no seat or
    vulnerability override that applies (the toy has none for a first-seat 1M)."""
    base, cands, boards, full, _ = setup
    gen = RV.run(boards, base, cands, layers=["quiet"], styles=STYLES, n_natural=N,
                 engine="uninterfered")
    for c in EDITS:
        assert _by_board(gen, c, "quiet", RV.ALL) == _by_board(full, c, "quiet", RV.ALL)
    old = {(t.arm, t.board_id, t.vul): t.calls for t in full.tables if t.layer == "quiet"}
    assert all(old[(t.arm, t.board_id, t.vul)] == t.calls for t in gen.tables)
    with pytest.raises(ValueError):
        RV.run(boards[:5], base, cands, layers=LAYERS, styles=STYLES, engine="uninterfered")
    with pytest.raises(ValueError):
        RV.run(boards[:5], base, cands, layers=["quiet"], styles=STYLES, engine="other")
