"""Decision wording, rule v1 (PRD §9.3, plan R1-2).

The report first gives four columns, then one sentence:
  direction  which arm the interval points to (or none)
  size       point estimate against the smallest effect worth acting on (delta)
  precision  half width against the target
  stability  agreement across opponent styles, sensitivity versions and holdout

The sentence only applies to the pre-registered primary question. Breakdowns are
leads to check on another batch (§9.6). An endpoint exactly at +/-delta counts as
reaching it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from tcwsim.stats.freq_ci import Interval

RULE_VERSION = "v1"

SUPPORT_CAND = "支持採用候選（限於本設定）"
LEAN_CAND = "偏向候選，但採用理由對〈{}〉敏感"
CAND_SMALL = "候選略好，但小於值得改的門檻"
SUPPORT_BASE = "支持維持基準"
BASE_SMALL = "基準略好，差距很小"
TINY = "差別很小（按本題標準），維持現行"
UNDETERMINED = "目前無法判定方向，精度不足"
UNSTABLE = "方向不穩定，維持現行"
HOLDOUT_FAIL = "主樣本的結論不成立"
HOLDOUT_WEAK = "保留批次未確認，但也未否定"


def classify(x: Interval, delta: float) -> str:
    """One interval against zero and +/-delta."""
    if x.lo > 0:
        return "cand" if x.est >= delta else "cand_small"
    if x.hi < 0:
        return "base" if x.est <= -delta else "base_small"
    if x.lo >= -delta and x.hi <= delta:
        return "tiny"
    return "undetermined"


def _sign(c: str) -> int:
    return 1 if c.startswith("cand") else -1 if c.startswith("base") else 0


@dataclass
class Decision:
    rule: str
    classes: dict[str, str]
    direction: str
    size: str
    precision: str
    stability: str
    sentence: str
    notes: list[str] = field(default_factory=list)


def decide(styles: Mapping[str, Interval], delta: float, target_half: float | None = None,
           sensitivity: Mapping[str, Mapping[str, Interval]] | None = None,
           holdout: Interval | None = None) -> Decision:
    """``styles``: primary layer, one interval per opponent style (per 24 boards).
    ``sensitivity``: name -> style -> interval for each sensitivity version."""
    cls = {k: classify(v, delta) for k, v in styles.items()}
    signs = {_sign(c) for c in cls.values()}
    notes: list[str] = []

    # precision
    halves = {k: v.half for k, v in styles.items()}
    if target_half is None:
        precision = "未設目標"
    else:
        miss = [k for k, h in halves.items() if h > target_half]
        precision = "達到目標" if not miss else "未達目標：" + "、".join(miss)

    # sensitivity: does any version flip or weaken the direction?
    sens_cls: dict[str, str] = {}
    for name, sv in (sensitivity or {}).items():
        for k, v in sv.items():
            sens_cls[f"{name}/{k}"] = classify(v, delta)

    if 1 in signs and -1 in signs:
        sentence, stability = UNSTABLE, "風格方向相反"
    elif signs == {1}:
        flips = [k for k, c in sens_cls.items() if _sign(c) < 0]
        if flips:
            sentence, stability = UNSTABLE, "敏感度翻轉：" + "、".join(flips)
        else:
            weak = [k for k, c in cls.items() if c == "cand_small"]
            weak_s = [k for k, c in sens_cls.items() if c != "cand"]
            if not weak and not weak_s:
                sentence, stability = SUPPORT_CAND, "穩定"
            elif len(weak) == len(cls):
                sentence, stability = CAND_SMALL, "穩定"
            else:
                what = weak + weak_s
                sentence = LEAN_CAND.format("、".join(what))
                stability = "部分低於門檻：" + "、".join(what)
    elif signs == {-1}:
        flips = [k for k, c in sens_cls.items() if _sign(c) > 0]
        if flips:
            sentence, stability = UNSTABLE, "敏感度翻轉：" + "、".join(flips)
        elif all(c == "base" for c in cls.values()):
            sentence, stability = SUPPORT_BASE, "穩定"
        else:
            sentence, stability = BASE_SMALL, "穩定"
    else:  # no style excludes zero
        if all(c == "tiny" for c in cls.values()):
            sentence, stability = TINY, "穩定"
        else:
            sentence, stability = UNDETERMINED, "—"

    direction = {1: "候選", -1: "基準"}.get(next(iter(signs)) if len(signs) == 1 else 0, "未定")
    if 1 in signs and -1 in signs:
        direction = "相反"
    ests = [v.est for v in styles.values()]
    size = ("達到門檻" if all(abs(e) >= delta for e in ests)
            else "都在門檻內" if all(abs(e) < delta for e in ests) else "部分達到")

    if holdout is not None:
        main = 1 if sentence in (SUPPORT_CAND, CAND_SMALL) or sentence.startswith("偏向候選") \
            else -1 if sentence in (SUPPORT_BASE, BASE_SMALL) else 0
        h = 1 if holdout.lo > 0 else -1 if holdout.hi < 0 else 0
        if main and h == -main:
            notes.append(sentence)
            sentence = HOLDOUT_FAIL
            stability = "保留批次明顯反向"
        elif main and h == 0 and (holdout.est > 0) != (main > 0):
            notes.append(HOLDOUT_WEAK)
    return Decision(RULE_VERSION, cls, direction, size, precision, stability, sentence, notes)
