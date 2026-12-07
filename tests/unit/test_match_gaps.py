"""Gap list per situation class (plan R3-7)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("bbdsl")

from tcwsim.audit import core
from tcwsim.match import gaps as G
from tests.unit.test_match_systems import TOY, play

# North 20, South 12: 32 combined (PBN order N E S W)
PBN = "N:AKQJ2.AK3.K32.32 8765.T987.T98.T9 T93.QJ2.QJ4.KQJ4 4.654.A765.A8765"


def dd(tricks: int) -> dict:
    return {s: {x: (tricks if s in "NS" else 13 - tricks) for x in "CDHSN"} for s in "NESW"}


def table(calls, layers, rules, status, contract, score=100, skipped=()):
    return {"calls": calls, "state": "done", "reason": "", "contract": contract, "score": score,
            "layers": layers, "rules": rules, "status": status, "skipped": list(skipped)}


CLS = {"開 1♠": [G.re.compile("^1S(/|$)")]}


def test_owed_call_stop_below_game_and_working_default():
    boards = [
        # 1S 2C: the definition has nothing for North's owed rebid; fallback fills it
        {"i": 0, "pbn": PBN, "dealer": "N", "dd": dd(10),
         "t": {"X": table("1S P 2C P 2S P 4S P P P", "nnfn",
                          ["1S", "1S/2C", "fallback-v1/longest", "1S/2C/2S/4S"],
                          ["原", "補", "", "預"], [4, "S", 0, "N"])}},
        # 1S 2S, then nothing written: stops in 2S with 33 HCP and a DD game (and slam)
        {"i": 1, "pbn": PBN, "dealer": "N", "dd": dd(12),
         "t": {"X": table("1S P 2S P P P", "nnp", ["1S", "1S/2S", "fallback-v1/no_match"],
                          ["原", "原", ""], [2, "S", 0, "N"], skipped=["1S/2S:suit_quality"])}},
        # another opening: not in the class
        {"i": 2, "pbn": PBN, "dealer": "N", "dd": dd(9),
         "t": {"X": table("1N P P P", "np", ["1NT", "fallback-v1/no_match"], ["", ""],
                          [1, "N", 0, "N"])}},
    ]
    out, reached = G.scan_run(boards, "X", CLS)
    g = out["開 1♠"]
    assert g.tables == 2 and "1NT" in reached
    assert [(i.path, i.n, i.example) for i in g.by_kind("欠叫沒寫")] == [("1S/2C", 1, 0)]
    assert [i.path for i in g.by_kind("局下停叫")] == ["1S/2S"]
    assert [i.path for i in g.by_kind("經過【預】")] == ["1S/2C/2S/4S"]
    assert [(i.path, i.extra) for i in g.by_kind("條件沒執行")] == [("1S/2S", "suit_quality")]
    assert g.by_kind("局停漏滿貫") == []          # 2♠ is below game, counted above
    assert g.clean_two == 1                        # board 0 used the fallback early


def test_render_on_a_run(tmp_path):
    meta, boards = play(tmp_path, {"X": TOY, "Y": TOY}, n=40)
    cls_file = tmp_path / "c.json"
    cls_file.write_text(json.dumps({"X": {"開 1♠": ["^1S(/|$)"], "開 1♥": ["^1H(/|$)"]}}),
                        encoding="utf-8")
    classes = G.load_classes(cls_file)
    text, rows = G.render(tmp_path / "run", boards, {"X": core.load(TOY)}, classes)
    assert text.startswith("# 三類局面的缺口清單") and "| X | 開 1♠ |" in text
    st, _ = G.scan_definition(core.load(TOY), classes["X"], set())
    assert st["開 1♠"].nodes >= 6 and st["開 1♠"].never == st["開 1♠"].nodes
    assert all(len(r) == len(G.TSV_HEAD) for r in rows["X"])
    assert Path(meta["paths"]["X"]).name == "toy.bbdsl.yaml"


def test_passed_responder_is_its_own_path():
    # North deals, passes; South opens 1♠ in third seat and North's 2♣ is the
    # passed-hand tree's call, not the 2/1 of the opening tree
    assert G.responder_passed("P P 1S P 2C P P P", "N")
    assert not G.responder_passed("P 1S P 2C P P", "N")      # East passed, South opens second
    bd = {"i": 5, "pbn": PBN, "dealer": "N", "dd": dd(8),
          "t": {"X": table("P P 1S P 2C P P P", "nnnp", ["Pass", "1S", "1S/2C", "fallback-v1/no_match"],
                           ["", "原", "補", ""], [2, "C", 0, "N"])}}
    two_over_one = {"2/1": [G.re.compile("^1S/2C(/|$)")], "開 1♠": [G.re.compile("^(P )?1S(/|$)")]}
    out, reached = G.scan_run([bd], "X", two_over_one)
    assert "2/1" not in out and out["開 1♠"].tables == 1
    assert "P 1S/2C" in reached and G._call("P 1S/2C") == "（已 Pass）1♠–2♣"


def test_passed_hand_trees_are_walked():
    doc = core.load(Path(__file__).resolve().parents[1] / "fixtures" / "toy-seats.bbdsl.yaml")
    keys = {k: n for k, _, n in G.walk_keys(doc)}
    assert {"P 1S/2C", "P 1S/2C/2S", "1S"} <= set(keys)
    _, infos = G.scan_definition(doc, {}, set())
    assert G.lookup(infos, "P 1S/2C").desc == "已 Pass 者的限制加叫"
    assert G.lookup(infos, "P 1S").desc == G.lookup(infos, "1S").desc    # not overridden
