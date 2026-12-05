"""Experiment spec, three-stage lock and reproduction pack (plan R1-3)."""

from __future__ import annotations

import pytest

from tcwsim.experiment import manifest as M
from tcwsim.experiment.spec import SpecError, load_spec

GOOD = """\
name: toy-accept
kind: variant
question: 開叫者接受門檻放寬是否較好？
positive: candidate
definitions:
  base: toy/base.bbdsl.yaml
  candidates: {wide: toy/wide.bbdsl.yaml}
opportunity:
  dealer: N
  opening: [1H, 1S]
  east: style
  south: {support_min: 4}
styles: [保守, 積極]
layers: [quiet, contest]
scoring: {type: imp, view: NS, vul: [none, NS, EW, both], combine: mean}
standards:
  primary: contest
  min_effect_per24: 0.05
  ci_halfwidth_per24: 0.025
  pilot_boards: 2000
  decision_rule: v1
seeds: {freq: 1, pilot: 2, main: 3, holdout: 4}
shortcut: none
"""


def write(tmp_path, text, name="s.yaml"):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


def test_good_spec_loads(tmp_path):
    s = load_spec(write(tmp_path, GOOD))
    assert s.name == "toy-accept" and s.kind == "variant"
    assert s.get("standards.primary") == "contest"
    assert s.get("opportunity.south.support_min") == 4
    assert s.get("nope.x", 7) == 7


def test_unknown_key_names_the_line(tmp_path):
    bad = GOOD.replace("shortcut: none", "shortcut: none\nshorcut: first_response")
    with pytest.raises(SpecError) as e:
        load_spec(write(tmp_path, bad))
    assert "第 24 行" in str(e.value) and "shorcut" in str(e.value)


def test_unknown_value_and_type_and_missing(tmp_path):
    bad = (GOOD.replace("east: style", "east: sometimes")
               .replace("pilot_boards: 2000", "pilot_boards: many")
               .replace("question: 開叫者接受門檻放寬是否較好？\n", ""))
    with pytest.raises(SpecError) as e:
        load_spec(write(tmp_path, bad))
    msg = str(e.value)
    assert "3 個問題" in msg
    assert "sometimes" in msg and "pilot_boards 的型別不對" in msg and "缺少必要欄位 question" in msg


def test_primary_must_be_a_layer(tmp_path):
    with pytest.raises(SpecError, match="primary"):
        load_spec(write(tmp_path, GOOD.replace("primary: contest", "primary: nonsense")))


def test_situation_candidates_checked(tmp_path):
    text = """\
name: s
kind: situation
question: q
definition: d.yaml
major: H
prefix: ["N:1H", "E:P"]
south: {hearts: 5}
bins: [[6, 7]]
baseline: system
candidates:
  - {call: 3H}
  - {call: 2H, modified: true, publc_meaning: x}
styles: [保守]
layers: [contest]
scoring: {type: imp}
standards: {primary: contest, pilot_boards: 100, decision_rule: v1}
seeds: {pilot: 1, main: 2, holdout: 3}
"""
    with pytest.raises(SpecError, match="publc_meaning"):
        load_spec(write(tmp_path, text))


def test_lock_stages(tmp_path):
    spec = load_spec(write(tmp_path, GOOD))
    lock = M.Lock(tmp_path / "run")
    assert lock.check(spec).stage == "none"
    lock.register(spec)
    # after the pilot: sample sizes may change ...
    s2 = load_spec(write(tmp_path, GOOD.replace("pilot_boards: 2000",
                                                "pilot_boards: 2000\n  main_boards: 6000"), "s2.yaml"))
    st = lock.check(s2)
    assert st.stage == "registered" and st.ok
    # ... but nothing else
    s3 = load_spec(write(tmp_path, GOOD.replace("min_effect_per24: 0.05", "min_effect_per24: 0.03"), "s3.yaml"))
    assert lock.check(s3).changed == ["standards.min_effect_per24"]
    s4 = load_spec(write(tmp_path, GOOD.replace("east: style", "east: always_pass"), "s4.yaml"))
    assert lock.check(s4).changed == ["opportunity.east"]
    # sealing freezes everything, including sample sizes and input fingerprints
    lock.seal(s2, {"base": "aaa"})
    st = lock.check(s2, {"base": "aaa"})
    assert st.stage == "sealed" and st.ok
    assert lock.check(spec, {"base": "aaa"}).changed == ["standards.main_boards"]
    assert lock.check(s2, {"base": "bbb"}).changed == ["input:base"]


def test_pack_roundtrip_and_hash_check(tmp_path):
    spec = load_spec(write(tmp_path, GOOD))
    d = tmp_path / "def.bbdsl.yaml"
    d.write_text("bbdsl: '0.3'\n", encoding="utf-8")
    res = tmp_path / "results.jsonl"
    res.write_text('{"x": 1}\n', encoding="utf-8")
    p = M.pack(spec, {"base": d}, [res], tmp_path / "out" / "pack.zip")
    m, dest = M.unpack(p, tmp_path / "clean")
    assert m.experiment == "toy-accept" and m.spec_text == spec.text
    assert (dest / m.inputs["base"]["file"]).read_text(encoding="utf-8") == "bbdsl: '0.3'\n"
    assert (dest / "results" / "results.jsonl").exists()
    assert m.environment["python"] and "endplay" in m.environment
    # a tampered input is refused
    import zipfile
    tampered = tmp_path / "t.zip"
    with zipfile.ZipFile(p) as zin, zipfile.ZipFile(tampered, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename.startswith("inputs/"):
                data = b"changed"
            zout.writestr(item, data)
    with pytest.raises(ValueError, match="does not match"):
        M.unpack(tampered, tmp_path / "clean2")
