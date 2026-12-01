"""Static analysis of the entry actions (M5 verification ② and ③).

For South in direct seat after East opens 1NT, deal many hands (unbiased conditioning)
and report: frequency of each call per defence, a hand-category x defence table, and
rule overlaps (hands for which more than one rule matched; priority decided).
"""

from __future__ import annotations

from collections import Counter, defaultdict

from tcwsim.bidding.auction import display
from tcwsim.deal.dealer import Dealer, balanced, hcp_between
from tcwsim.hand.evaluate import Hand, deal_hands
from tcwsim.systems.defenses import ALL, Context, Defence, min_hcp

CATEGORIES = [
    "雙高 5-4+",
    "♠ + 低花 5-4+",
    "♥ + 低花 5-4+",
    "雙低 5-5+",
    "單套高花 6+",
    "單套低花 6+",
    "單套高花 5 張",
    "15+ 平均",
    "其他",
]



# Texts the two partners approved, by SHA-256 prefix of the text before the 【…】 tag,
# with the date. The status column is read from this register, never from the tag
# alone: an edited text no longer matches and shows up as needing a new sign-off.
SIGNED = {
    "bd6b053e15f1": "2026-11-29",  # 兩大牌／長套好
    "02a8083970b5": "2026-11-29",  # 低花 4-4 的 ♥ 雙套叫 2♦
    "bf7b58136376": "2026-11-29",  # 7 張高花依點力分 3M／2M
}


def signoff_status(note: str) -> str:
    """待決 / 同意（日期）/ 退回 / 文字已改需重簽, for one note of a Defence."""
    import hashlib

    text = note.split("【")[0]
    tag = note[len(text):]
    if "退回" in tag:
        return "退回"
    if "已簽核" not in tag:
        return "待決"
    date = SIGNED.get(hashlib.sha256(text.encode()).hexdigest()[:12])
    return f"同意（{date}）" if date else "文字已改，需重簽"

def category(h: Hand) -> str:
    """Disjoint shape category (no strength filter except 15+ balanced)."""
    ln = {s: h.length(s) for s in "SHDC"}

    def two(a: str, b: str) -> bool:
        return min(ln[a], ln[b]) >= 4 and max(ln[a], ln[b]) >= 5

    if two("S", "H"):
        return "雙高 5-4+"
    if two("S", "D") or two("S", "C"):
        return "♠ + 低花 5-4+"
    if two("H", "D") or two("H", "C"):
        return "♥ + 低花 5-4+"
    if ln["D"] >= 5 and ln["C"] >= 5:
        return "雙低 5-5+"

    def others4(s: str) -> bool:
        return any(ln[t] >= 4 for t in "SHDC" if t != s)

    if any(ln[m] >= 6 and not others4(m) for m in "SH"):
        return "單套高花 6+"
    if any(ln[m] >= 6 and not others4(m) for m in "DC"):
        return "單套低花 6+"
    if any(ln[m] == 5 and not others4(m) for m in "SH"):
        return "單套高花 5 張"
    if h.is_balanced and h.hcp >= 15:
        return "15+ 平均"
    return "其他"


def analyse(n: int, weak_nt: bool, vulnerable: bool, seed: int, defences: list[Defence]):
    lo, hi = (12, 14) if weak_nt else (15, 17)
    dealer = Dealer(seed=seed, batch_size=50_000)
    ctx = Context(vulnerable=vulnerable, weak_nt=weak_nt)
    calls: dict[str, Counter[str]] = {d.code: Counter() for d in defences}
    by_cat: dict[str, dict[str, Counter[str]]] = {d.code: defaultdict(Counter) for d in defences}
    cat_count: Counter[str] = Counter()
    overlaps: dict[str, Counter[tuple[str, ...]]] = {d.code: Counter() for d in defences}
    for batch in dealer.batches(n, lambda b: hcp_between(b, "E", lo, hi) & balanced(b, "E")):
        for i in range(len(batch)):
            south = deal_hands(batch.pbn(i))["S"]
            cat = category(south)
            cat_count[cat] += 1
            for d in defences:
                call = d.choose(south, ctx)
                calls[d.code][call] += 1
                by_cat[d.code][cat][call] += 1
                m = d.matching(south, ctx)
                if len(m) > 1:
                    overlaps[d.code][tuple(m)] += 1
    return calls, by_cat, cat_count, overlaps


def _pct(x: int, n: int) -> str:
    return f"{100 * x / n:.1f}" if n else "—"


def render(n: int, seed: int) -> str:
    out = [
        "# 對抗 1NT 進場叫品：定義對照與靜態分析",
        "",
        ("> 由 `tcwsim.systems.entry_report` 自動產生。§1 的定義、共用門檻與 §1.1 各項已於 "
         "2026-11-29 經兩人簽核；§2–§4 是檢查定義是否合理的統計。"),
        f"> 樣本：東家開 1NT（平均），南家為直接位置，每個條件 {n:,} 副（無偏條件發牌，種子 {seed}）。",
        "",
        "## 1. 定義",
        "",
        "共用進場門檻（取自台中王制 §16.2.2；平衡位置各減 2 點）：",
        "",
        "| 牌型 | 無身價 | 有身價 |",
        "| --- | --- | --- |",
    ]
    nv, v = Context(False), Context(True)
    for kind, label in [("two54", "雙套 5-4"), ("two55", "雙套 5-5 以上"),
                        ("one6", "6 張以上單套"), ("one5", "5 張單套（只有自然類方案使用）"),
                        ("pen", "罰倍 X（平均或半平均）")]:
        out.append(f"| {label} | {min_hcp(kind, nv)}+ | {min_hcp(kind, v)}+ |")
    out.append("")
    pending = [(d.code, x) for d in ALL for x in d.notes if "簽核" in x or "退回" in x]
    out += ["### 1.1 原文未明定、須經兩人簽核的作法", "",
            "| # | 方案 | 暫定作法 | 狀態 |", "| --- | --- | --- | --- |"]
    seen = set()
    for k, (code, note) in enumerate([p for p in pending
                                      if not (p[1] in seen or seen.add(p[1]))], 1):
        out.append(f"| {k} | {code} | {note.split('【')[0]} | {signoff_status(note)} |")
    out.append("")
    for d in ALL:
        out += [f"### {d.code}｜{d.name}（{d.source}）", "",
                "| 優先序 | 叫品 | 意義 |", "| --- | --- | --- |"]
        for k, r in enumerate(d.rules, 1):
            out.append(f"| {k} | {display(r.call)} | {r.meaning} |")
        if d.notes:
            out += [""] + [f"- {x}" for x in d.notes]
        out.append("")

    for weak in (False, True):
        for vul in (False, True):
            calls, by_cat, cat_count, overlaps = analyse(n, weak, vul, seed, ALL)
            title = f"{'弱 NT 12–14' if weak else '強 NT 15–17'}，我方{'有' if vul else '無'}身價"
            total = sum(cat_count.values())
            out += [f"## 2. 觸發率｜{title}", "",
                    "| 方案 | 進場 % | 各叫品 % |", "| --- | --- | --- |"]
            for d in ALL:
                c = calls[d.code]
                act = total - c["P"]
                detail = "、".join(f"{display(k)} {_pct(x, total)}" for k, x in
                                   sorted(c.items(), key=lambda kv: -kv[1]) if k != "P")
                out.append(f"| {d.code} | {_pct(act, total)} | {detail} |")
            out += ["", f"## 3. 手牌類型 × 方案｜{title}", "",
                    ("每格：該類型手牌的進場率 %（括號內為最常用的叫品）。"
                     "未進場多半是點力不到共用門檻。"), "",
                    "| 類型 | 佔比 % | " + " | ".join(d.code for d in ALL) + " |",
                    "| --- | --- | " + " | ".join("---" for _ in ALL) + " |"]
            for cat in CATEGORIES:
                cells = []
                for d in ALL:
                    cc = by_cat[d.code][cat]
                    if not cc:
                        cells.append("—")
                        continue
                    n_cat = cat_count[cat]
                    acted = n_cat - cc["P"]
                    bids = [(k, x) for k, x in cc.most_common() if k != "P"]
                    main = display(bids[0][0]) if bids else "—"
                    cells.append(f"{_pct(acted, n_cat)}（{main}）")
                out.append(f"| {cat} | {_pct(cat_count[cat], total)} | " + " | ".join(cells) + " |")
            out += ["", f"## 4. 規則重疊（依優先序解決）｜{title}", "",
                    "| 方案 | 重疊組合（命中規則，依優先序） | 副數 |", "| --- | --- | --- |"]
            rows = 0
            for d in ALL:
                for combo, x in overlaps[d.code].most_common(4):
                    out.append(f"| {d.code} | {' > '.join(display(c) for c in combo)} | {x} |")
                    rows += 1
            if not rows:
                out.append("| — | 無 | — |")
            out.append("")
    return "\n".join(out)


if __name__ == "__main__":
    import sys
    from pathlib import Path

    sys.stdout.reconfigure(encoding="utf-8")
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 20_000
    target = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("defs/REVIEW.md")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render(n, seed=20261129), encoding="utf-8")
    print("written", target)
