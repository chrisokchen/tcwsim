"""Paired scoring (PRD §9.1, AT-08 public part)."""

from __future__ import annotations

import pytest

from tcwsim.bidding.auction import Contract
from tcwsim.experiment import scoring as S
from tcwsim.report import records as R

DD = {"N": {"H": 10, "S": 9, "N": 9}, "S": {"H": 10}, "E": {"S": 8}, "W": {}}


def table(arm, vul, score, state=R.DONE, reason="", calls=("1H", "P", "4H", "P", "P", "P")):
    return R.TableRun(experiment="t", batch="b", arm=arm, layer="L2", style="保守", vul=vul,
                      fingerprint="f", board_id="1", calls=list(calls), state=state,
                      reason=reason, ns_score=score)


def test_difference_then_imp():
    # +620 against +170: IMP(450) = 10, not IMP(620) - IMP(170) = 7
    assert S.cell_d(620, 170) == 10
    assert S.cell_d(170, 620) == -10
    assert S.cell_d(420, 420) == 0


def test_ns_score_and_vulnerability():
    assert S.ns_score(4, "H", 0, "N", DD, "none") == 420
    assert S.ns_score(4, "H", 0, "N", DD, "NS") == 620
    assert S.ns_score(4, "H", 0, "N", DD, "EW") == 420
    assert S.ns_score(None) == 0                              # passed out: a legal zero


def test_defenders_score_has_ns_sign():
    # East plays 3♠ doubled with 8 tricks: one down doubled
    assert S.ns_score(3, "S", 1, "E", DD, "none") == 100
    assert S.ns_score(3, "S", 1, "E", DD, "EW") == 200
    assert S.ns_score(3, "S", 0, "E", DD, "none") == 50


def test_missing_dd_is_not_zero():
    with pytest.raises(S.MissingDD):
        S.ns_score(4, "S", 0, "S", DD, "none")


def test_score_contract_object():
    assert S.score_contract(Contract(4, "H", 0, "S"), DD, "both") == 620
    assert S.score_contract(None, DD, "both") == 0


def test_pair_board_complete_and_bounds():
    vals = {"none": (620, 170), "NS": (620, 170), "EW": (420, 420), "both": (170, 620)}
    base = [table("A", v, b) for v, (c, b) in vals.items()]
    cand = [table("B", v, c) for v, (c, b) in vals.items()]
    pb = S.pair_board(base, cand)
    assert [c.d for c in pb.cells] == [10, 10, 0, -10]
    assert pb.complete and pb.d_mean == 2.5
    assert pb.bounds() == (2.5, 2.5)


def test_one_unscorable_table_keeps_board_incomplete():
    base = [table("A", v, 0) for v in R.VULS]
    cand = [table("B", "none", 130), table("B", "NS", 0), table("B", "EW", -130),
            table("B", "both", None, state=R.UNSCORABLE, reason=R.FORCING_UNRESOLVED)]
    pb = S.pair_board(base, cand)
    assert [c.d for c in pb.cells] == [4, 0, -4, None]
    assert not pb.complete and pb.d_mean is None
    assert pb.bounds() == (-6.0, 6.0)          # three known cells +4, 0, -4; one unknown ±24
    assert pb.cells[3].reason == "B:forcing"


def test_first_difference():
    assert S.first_difference(["1H", "P", "3C"], ["1H", "P", "4H"]) == 2
    assert S.first_difference(["1H", "P"], ["1H", "P"]) is None
    assert S.first_difference(["1H"], ["1H", "P"]) == 1


def test_pairing_guards():
    a = table("A", "none", 0)
    b = table("B", "NS", 0)
    with pytest.raises(ValueError):
        S.pair_cell(a, b)


def test_fingerprint_independent_of_start_seat():
    n = "N:AKQJ.T98.765.432 T98.765.432.AKQJ 765.432.AKQJ.T98 432.AKQJ.T98.765"
    e = "E:T98.765.432.AKQJ 765.432.AKQJ.T98 432.AKQJ.T98.765 AKQJ.T98.765.432"
    assert R.fingerprint(n) == R.fingerprint(e)


def test_jsonl_roundtrip(tmp_path):
    base = [table("A", v, 0) for v in R.VULS]
    cand = [table("B", v, 50) for v in R.VULS]
    base[0].trace = [R.CallTrace(seat="N", call="1H", rule_id="1H", status="原")]
    pb = S.pair_board(base, cand, tags={"s_hcp": 7})
    p = tmp_path / "x.jsonl.gz"
    R.write_jsonl(p, base + [pb])
    back = list(R.read_jsonl(p))
    assert back[0].trace[0].status == "原"
    assert back[-1].cells[0].d == 2 and back[-1].tags == {"s_hcp": 7}
