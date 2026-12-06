"""Experiment statistics and decision wording (PRD §9.2-9.4, AT-12)."""

from __future__ import annotations

import numpy as np
import pytest

from tcwsim.report import records as R
from tcwsim.stats import decide as D
from tcwsim.stats.freq_ci import (
    Interval,
    board_bootstrap,
    missing_from_values,
    missing_summary,
    per24_interval,
    sample_size,
)

I = Interval
DELTA = 0.05


def test_at12_q1_baseline_supports_candidate():
    d = D.decide({"保守": I(0.141, 0.123, 0.158, 0), "積極": I(0.076, 0.061, 0.091, 0)},
                 DELTA, target_half=0.025)
    assert d.sentence == D.SUPPORT_CAND
    assert d.direction == "候選" and d.size == "達到門檻" and d.precision == "達到目標"


def test_at12_q1_wide_is_sensitive():
    # the widened acceptance version as its own run: aggressive style falls below delta
    d = D.decide({"保守": I(0.101, 0.083, 0.119, 0), "積極": I(0.041, 0.026, 0.056, 0)}, DELTA)
    assert d.sentence == D.LEAN_CAND.format("積極")
    # and as a sensitivity version of the baseline run
    d = D.decide({"保守": I(0.141, 0.123, 0.158, 0), "積極": I(0.076, 0.061, 0.091, 0)}, DELTA,
                 sensitivity={"放寬接受門檻": {"保守": I(0.101, 0.083, 0.119, 0),
                                               "積極": I(0.041, 0.026, 0.056, 0)}})
    assert d.sentence == D.LEAN_CAND.format("放寬接受門檻/積極")


def test_at12_q2_tiny():
    d = D.decide({"保守": I(0.001, -0.015, 0.016, 0), "積極": I(-0.006, -0.020, 0.008, 0)}, DELTA)
    assert d.sentence == D.TINY


def test_at12_synthetic_base_and_undetermined():
    assert D.decide({"x": I(-0.12, -0.15, -0.09, 0)}, DELTA).sentence == D.SUPPORT_BASE
    d = D.decide({"x": I(0.02, -0.16, 0.20, 0)}, DELTA, target_half=0.025)
    assert d.sentence == D.UNDETERMINED and d.precision.startswith("未達目標")


def test_negative_small_is_not_called_below_threshold_for_candidate():
    # a candidate clearly worse than baseline but by less than delta
    assert D.decide({"x": I(-0.03, -0.04, -0.02, 0)}, DELTA).sentence == D.BASE_SMALL


def test_endpoint_exactly_delta_counts_as_reaching():
    assert D.classify(I(0.05, 0.01, 0.09, 0), DELTA) == "cand"
    assert D.classify(I(-0.05, -0.09, -0.01, 0), DELTA) == "base"
    assert D.classify(I(0.0, -0.05, 0.05, 0), DELTA) == "tiny"


def test_opposite_styles_and_sensitivity_flip_are_unstable():
    d = D.decide({"a": I(0.1, 0.05, 0.15, 0), "b": I(-0.1, -0.15, -0.05, 0)}, DELTA)
    assert d.sentence == D.UNSTABLE
    d = D.decide({"a": I(0.1, 0.05, 0.15, 0)}, DELTA, sensitivity={"s": {"a": I(-0.1, -0.2, -0.01, 0)}})
    assert d.sentence == D.UNSTABLE


def test_holdout_reversed_or_weak():
    main = {"a": I(0.1, 0.06, 0.14, 0)}
    d = D.decide(main, DELTA, holdout=I(-0.08, -0.12, -0.03, 0))
    assert d.sentence == D.HOLDOUT_FAIL and d.notes == [D.SUPPORT_CAND]
    d = D.decide(main, DELTA, holdout=I(-0.01, -0.05, 0.03, 0))
    assert d.sentence == D.SUPPORT_CAND and D.HOLDOUT_WEAK in d.notes


def test_missing_example_from_prd():
    m = missing_from_values([1.0] * 90, 10)
    assert (m.complete_mean, m.known_contribution) == (1.0, 0.9)
    assert m.lo == pytest.approx(-1.5) and m.hi == pytest.approx(3.3)


def _board(ds):
    cells = [R.PairCell(vul=v, base_key="", cand_key="", base_state="", cand_state="", d=d)
             for v, d in zip(R.VULS, ds, strict=True)]
    return R.PairBoard("f", "1", "B", "A", "L2", "s", cells)


def test_missing_summary_from_boards():
    m = missing_summary([_board([4, 4, 4, 4]), _board([4, 0, -4, None])])
    assert m.complete == 1 and m.complete_mean == 4 and m.known_contribution == 2
    assert (m.lo, m.hi) == ((4 - 6) / 2, (4 + 6) / 2)


def test_board_bootstrap_keeps_columns_paired():
    rng = np.random.default_rng(1)
    v = np.column_stack([np.arange(10.0), np.arange(10.0) + 1])
    a, b = board_bootstrap(v, rng, 500)
    assert (a.est, b.est) == (4.5, 5.5)
    assert b.lo - a.lo == pytest.approx(1) and b.hi - a.hi == pytest.approx(1)
    assert board_bootstrap(np.zeros((0, 1)), rng)[0].n == 0


def test_per24_hand_calculation():
    rng = np.random.default_rng(2)
    x = per24_interval([1.73] * 100, 6759, 2_000_000, rng)
    assert x.est == pytest.approx(24 * 6759 / 2_000_000 * 1.73)
    assert round(x.est, 3) == 0.140
    assert x.lo < x.est < x.hi                      # rate error widens the interval
    y = per24_interval([1.73] * 100, 0.5, None, rng)  # exact rate
    assert y.est == y.lo == y.hi == pytest.approx(24 * 0.5 * 1.73)


def test_sample_size_formula():
    n = sample_size(0.0053, 4, 0.025)
    assert n == int(np.ceil((1.96 * 24 * 0.0053 * 4 / 0.025) ** 2))
    assert 1500 < n < 1700                            # PRD §9.3: about 1,600


# ------------------------------------------------- holdout per style, rule v2
MAIN = {"保守": I(0.074, 0.059, 0.088, 0), "積極": I(0.062, 0.050, 0.075, 0)}


def test_holdout_checked_style_by_style():
    ok = D.decide(MAIN, DELTA, 0.025, holdout={"保守": I(0.087, 0.072, 0.103, 0),
                                                "積極": I(0.073, 0.060, 0.088, 0)})
    assert ok.sentence == D.SUPPORT_CAND and ok.notes == []
    # only the second style reverses: the single-interval form would not see it
    bad = D.decide(MAIN, DELTA, 0.025, holdout={"保守": I(0.08, 0.06, 0.10, 0),
                                                 "積極": I(-0.04, -0.07, -0.01, 0)})
    assert bad.sentence == D.HOLDOUT_FAIL and bad.stability.endswith("積極")
    first_only = D.decide(MAIN, DELTA, 0.025, holdout=I(0.08, 0.06, 0.10, 0))
    assert first_only.sentence == D.SUPPORT_CAND
    # same direction but one style below the threshold: kept, with a note
    near = D.decide(MAIN, DELTA, 0.025, holdout={"保守": I(0.08, 0.06, 0.10, 0),
                                                  "積極": I(0.04, 0.02, 0.06, 0)})
    assert near.sentence == D.SUPPORT_CAND
    assert near.notes == ["保留批次的點估計低於門檻：積極"]


def test_rule_v2_direction_pending_when_missing_could_flip():
    styles = {"保守": I(0.10, 0.08, 0.12, 0), "積極": I(0.09, 0.07, 0.11, 0)}
    v1 = D.decide(styles, DELTA, 0.025, missing={"保守": (-0.2, 0.5), "積極": (0.01, 0.3)})
    assert v1.rule == "v1" and v1.sentence == D.SUPPORT_CAND        # v1 ignores missing
    v2 = D.decide(styles, DELTA, 0.025, missing={"保守": (-0.2, 0.5), "積極": (0.01, 0.3)},
                  rule="v2")
    assert v2.rule == "v2" and v2.sentence.startswith("全體方向待定：")
    assert "（保守）" in v2.sentence and v2.sentence.endswith(D.SUPPORT_CAND)
    calm = D.decide(styles, DELTA, 0.025, missing={"保守": (0.01, 0.5)}, rule="v2")
    assert calm.sentence == D.SUPPORT_CAND
    base = D.decide({"保守": I(-0.1, -0.12, -0.08, 0)}, DELTA, 0.025,
                    missing={"保守": (-0.3, 0.02)}, rule="v2")
    assert base.sentence.startswith("全體方向待定") and base.sentence.endswith(D.SUPPORT_BASE)
    none = D.decide({"保守": I(0.0, -0.1, 0.1, 0)}, DELTA, 0.025,
                    missing={"保守": (-1, 1)}, rule="v2")
    assert none.sentence == D.UNDETERMINED                          # no direction to flip
    with pytest.raises(ValueError, match="v9"):
        D.decide(styles, DELTA, rule="v9")


@pytest.mark.parametrize("name", ["q1", "q2", "synthetic"])
def test_rule_v2_equals_v1_without_missing(name):
    cases = {"q1": {"保守": I(0.141, 0.123, 0.158, 0), "積極": I(0.076, 0.061, 0.091, 0)},
             "q2": {"保守": I(0.003, -0.002, 0.008, 0)},
             "synthetic": {"保守": I(-0.06, -0.09, -0.03, 0)}}
    a = D.decide(cases[name], DELTA, 0.025)
    b = D.decide(cases[name], DELTA, 0.025, rule="v2")
    assert (a.sentence, a.direction, a.size, a.stability) == \
        (b.sentence, b.direction, b.size, b.stability)
