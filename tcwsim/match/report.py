"""Report of a match-format-A run (plan R3-4, R3-5; PRD SYS-03 to SYS-06, RPT-05, §9.6).

Order (PRD §10): conclusion, header, main table, funnel and quality, working
defaults, coverage, strengths table per pair, other views, first divergences,
examples. Only the per-24 result of each pair over all boards is a pre-specified
question; every split is a lead to be confirmed on other boards (§9.6), and the
number of classes compared is printed with it.
"""

from __future__ import annotations

import itertools
from collections import Counter, defaultdict
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

from tcwsim.match import analysis as A
from tcwsim.stats.freq_ci import board_bootstrap, missing_from_values

SYM = {"S": "♠", "H": "♥", "D": "♦", "C": "♣", "N": "NT"}
TOP = 12
MIN_N = 30            # a class needs this many scorable pairs to be ranked "per occurrence"
COMMON = 0.02         # "common" = at least this share of the boards
COVER_GAP = 0.10      # SYS-05: flag a class whose scorable rates differ by more


def call(c: str) -> str:
    if c[0].isdigit():
        return c[0] + SYM[c[1]]
    return c


def calls(s: str) -> str:
    return " ".join(call(c) for c in s.split()) if s else "（開頭）"


def contract(c: list | None) -> str:
    if c is None:
        return "全 Pass"
    return f"{c[0]}{SYM[c[1]]}{'X' * c[2]} {c[3]}"


def _pct(x: float) -> str:
    return f"{x:.1%}"


def _ci(v: np.ndarray, rng, scale: float = 1.0) -> str:
    if len(v) == 0:
        return "—"
    iv = board_bootstrap(v * scale, rng, n_boot=2000)[0]
    return f"{iv.est:+.2f} [{iv.lo:+.2f}, {iv.hi:+.2f}]"


def conclusion(est: float, lo: float, hi: float, a: str, b: str,
               bounds: tuple[float, float] | None = None) -> str:
    """One sentence (PRD §9.3). ``bounds`` are the per-24 bounds of the mean over all
    boards, unscorable ones included (§9.2): when the interval excludes 0 but the
    bounds do not, the sentence starts with 全體方向待定 (C1 review, 12/05)."""
    if bounds is not None and (lo > 0 or hi < 0) and bounds[0] < 0 < bounds[1]:
        return ("全體方向待定（不可評的牌可能翻轉方向）："
                + conclusion(est, lo, hi, a, b))
    if lo > 0:
        return f"{b} 比 {a} 好，每 24 副 {est:+.2f} IMP（95% 區間 {lo:+.2f} 到 {hi:+.2f}）"
    if hi < 0:
        return f"{a} 比 {b} 好，每 24 副 {-est:+.2f} IMP（95% 區間 {-hi:+.2f} 到 {-lo:+.2f}）"
    return f"{a} 與 {b} 分不出高下：每 24 副 {est:+.2f} IMP，95% 區間 {lo:+.2f} 到 {hi:+.2f} 跨過 0"


def class_table(rows: list[A.Row], key: Callable[[A.Row], str], n_all: int, rng
                ) -> list[dict[str, Any]]:
    """Per class: share of boards, scorable pairs, mean per occurrence with its
    interval, contribution per 24 boards (24 x class sum / all scored boards)."""
    groups: dict[str, list[A.Row]] = defaultdict(list)
    for r in rows:
        groups[key(r)].append(r)
    n_scored = sum(1 for r in rows if r.d is not None) or 1
    out = []
    for k, g in groups.items():
        v = np.array([r.d for r in g if r.d is not None], dtype=float)
        out.append({"key": k, "n": len(g), "share": len(g) / n_all, "scored": len(v),
                    "mean": float(v.mean()) if len(v) else 0.0,
                    "ci": _ci(v, rng) if len(v) >= 2 else "—",
                    "contrib": 24 * float(v.sum()) / n_scored,
                    "diff": sum(1 for r in g if r.d) / len(g)})
    return out


def _class_rows(L: list[str], items: list[dict], head: str = "分類") -> None:
    L += [f"| {head} | 佔全部 | 可比的牌 | 有差的比例 | 每遇一次（IMP） | 對每 24 副的貢獻 |",
          "| --- | ---: | ---: | ---: | --- | ---: |"]
    for c in items:
        L.append(f"| {c['key']} | {_pct(c['share'])} | {c['scored']:,} | {_pct(c['diff'])} "
                 f"| {c['ci'] if c['ci'] != '—' else format(c['mean'], '+.2f')} | {c['contrib']:+.3f} |")


def build(meta: dict[str, Any], boards: list[dict[str, Any]], out_dir: str | Path,
          seed_rng: int = 0) -> str:
    fp = meta["fingerprint"]
    names = list(fp["systems"])
    n = len(boards)
    rng = np.random.default_rng(seed_rng)
    feats = {bd["i"]: A.features(bd["pbn"], bd["dealer"], bd["vul"]) for bd in boards}
    pairs = [A.pair(boards, a, b, feats) for a, b in itertools.combinations(names, 2)]
    stats = {k: A.system_stats(boards, k) for k in names}
    L: list[str] = ["# 整套制度比較：比賽方式甲（無干擾）", ""]

    # ---- 1 conclusion
    L += ["## 結論", "", ("內部試算（制度內容尚未經搭檔簽核）。只有下表「每 24 副」是預先指定的問題；"
          "其餘細分都是線索，要另一批牌確認。"), ""]
    main = []
    rng_stop = np.random.default_rng(seed_rng + 1)    # own stream: other intervals unchanged
    stopped = []
    for p in pairs:
        v = np.array([r.d for r in p.scored], dtype=float)
        iv = board_bootstrap(v * 24, rng, n_boot=4000)[0]
        main.append((p, v, iv))
        miss = missing_from_values(list(v), n - len(v))
        L.append(f"- {conclusion(iv.est, iv.lo, iv.hi, p.a, p.b, (24 * miss.lo, 24 * miss.hi))}")
        # stop rule (plan R3): the verdict must survive dropping every board where
        # either table used a working default (【預】)
        w = np.array([r.d for r in p.scored if not (r.pre_a or r.pre_b)], dtype=float)
        if len(w) < MIN_N:
            stopped.append(p)
            L.append(f"  - **停損**：兩桌都沒經過【預】的牌只有 {len(w)} 副，無法檢查方向；"
                     "這組只讀開叫與前兩輪（SYS-03）。")
            continue
        iw = board_bootstrap(w * 24, rng_stop, n_boot=4000)[0]
        same = A.verdict(iv.lo, iv.hi) == A.verdict(iw.lo, iw.hi)
        tail = f"只看兩桌都沒經過【預】的 {len(w):,} 副：{conclusion(iw.est, iw.lo, iw.hi, p.a, p.b)}"
        if same:
            L.append(f"  - {tail}；方向相同。")
        else:
            stopped.append(p)
            L.append(f"  - **停損**：{tail}，判斷不同。這組的每 24 副、強弱表都不判讀，"
                     "先回制度審查；只讀「漏斗與品質」「第一個分歧」（SYS-03）。")
    stop_ids = {id(p) for p in stopped}
    if stopped:
        L += ["", (f"**停損觸發**（計畫 R3）：{len(stopped)} 組比較拿掉經過【預】的牌後判斷改變。"
                   "差距主要來自工作預設時，先補條文，只報開叫與前兩輪。")]
    L.append("")

    # ---- 2 header
    L += ["## 抬頭", "",
          (f"- 牌：{n:,} 副隨機牌（種子 {fp['seed']}），第 i 副由 NESW[i mod 4] 發牌，"
          "身價依 i 輪替（無、南北、東西、雙方，每 4 副換一次）；**每副只叫輪替到的那一個身價**（12/06 決定）"),
          ("- 叫牌：南北用各制度、東西全程 Pass；tcwsim 通用無干擾引擎，嚴格模式；"
          f"定義檔沒有叫品而欠一叫時用共用收尾 `{fp['fallback']}`"),
          "- 計分：雙明手，南北方向；每副的值 = IMP（B 南北分 − A 南北分），先相減再換 IMP",
          f"- 重演一副：`tcwsim match {Path(out_dir).as_posix()} --show <牌號>`", "",
          "| 制度 | 定義檔 | SHA-256（前 12 碼） |", "| --- | --- | --- |"]
    for k in names:
        L.append(f"| {k} | `{Path(meta['paths'][k]).name}` | `{fp['systems'][k][:12]}` |")
    L.append("")

    # ---- 3 main table
    L += ["## 主表", "",
          ("| A | B | 兩桌都可評 | 叫序不同 | 合約不同 | 每 24 副（B − A，95%） | 每副差的標準差 "
          "| 完整個案均值 | 已知部分的貢獻 | 全體均值的界限 |"),
          "| --- | --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | --- |"]
    for p, v, iv in main:
        sc = p.scored
        fdiv = sum(1 for r in p.rows if r.div) / n
        fout = sum(1 for r in sc if r.out != "同合約") / max(len(sc), 1)
        miss = missing_from_values(list(v), n - len(v))
        L.append(f"| {p.a} | {p.b} | {len(sc):,}（{len(sc) / n:.1%}） | {_pct(fdiv)} | {_pct(fout)} "
                 f"| {iv.est:+.2f} [{iv.lo:+.2f}, {iv.hi:+.2f}] | {v.std(ddof=1):.2f} "
                 f"| {miss.complete_mean:+.3f} | {miss.known_contribution:+.3f} "
                 f"| [{miss.lo:+.3f}, {miss.hi:+.3f}] |")
    L += ["", "界限：不可評的牌每副以 ±24 IMP 計（PRD §9.2）；完整個案均值與已知貢獻是每副的值，不是每 24 副。", ""]

    # ---- 4 funnel and quality (SYS-03)
    L += ["## 漏斗與品質（每套制度自己）", "",
          ("| 制度 | 可評的桌 | 用到收尾 | 本方有開叫 | 開叫出自定義檔 | 前兩輪用到收尾 "
           "| 前兩輪在定義檔沒寫處停叫 | 前兩輪條件全部執行 | 漏滿貫 | 合約打不成 | 經過【預】 "
           "| 定義檔叫品有標 status |"),
          "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for k in names:
        s = stats[k]
        op = max(s.opened, 1)
        L.append(f"| {k} | {_pct(s.scorable / s.tables)} | {_pct(s.fallback_tables / s.tables)} "
                 f"| {_pct(s.opened / s.tables)} | {_pct(s.open_node / op)} "
                 f"| {_pct(s.two_fallback / op)} | {_pct(s.two_silent / op)} | {_pct(s.clean / op)} "
                 f"| {_pct(s.missed_slam / max(s.scorable, 1))} | {_pct(s.down / max(s.scorable, 1))} "
                 f"| {_pct(s.pre / s.tables)} "
                 f"| {_pct(s.tagged / s.node_calls) if s.node_calls else '—'} |")
    L += ["", ("「前兩輪」= 本方開叫與之後本方的三個叫品，以本方有開叫的桌為分母。"
               "「在定義檔沒寫處停叫」= 沒人欠叫、定義檔沒有下一個叫品，於是 Pass，叫牌可能就此結束："
               "多半是正常停在示弱或要打之後，也可能是定義檔沒寫完。"
               "「漏滿貫」= 沒叫滿貫而南北雙明手能做 12 墩以上；「合約打不成」= 雙明手下宕。"
          "「經過【預】」只數得到有標 status 的叫品；最後一欄是本方從定義檔叫出的叫品裡有標的比例，"
          "比例低時【預】的影響會被低估（SMP、2/1 只標了三類局面，R3-1）。"), "",
          "| 制度 | 不可評的原因 | 桌數 |", "| --- | --- | ---: |"]
    for k in names:
        for why, c in stats[k].reasons.most_common(5):
            L.append(f"| {k} | {why} | {c:,} |")
    L.append("")

    # ---- 5 working defaults (RPT-05)
    L += ["## 工作預設的影響（RPT-05）", "",
          "兩桌有沒有經過【預】的四種組合，各自對每 24 副的貢獻。", "",
          "| A | B | A 有【預】 | B 有【預】 | 牌數 | 對每 24 副的貢獻 |",
          "| --- | --- | --- | --- | ---: | ---: |"]
    for p, _v, _iv in main:
        n_sc = max(len(p.scored), 1)
        for pa, pb in ((False, False), (True, False), (False, True), (True, True)):
            g = [r.d for r in p.scored if r.pre_a == pa and r.pre_b == pb]
            L.append(f"| {p.a} | {p.b} | {'是' if pa else '否'} | {'是' if pb else '否'} "
                     f"| {len(g):,} | {24 * sum(g) / n_sc:+.3f} |")
    L.append("")
    L += [("**依局面**：拿掉任一桌經過【預】的牌，每遇一次的方向會不會反過來（計畫 R3 停損）。"
           f"依貢獻絕對值列前 {TOP} 個局面；反過來的標 ⚠，該局面先回制度審查。"
           f"沒【預】的牌不足 {MIN_N} 副標「—」。"), ""]
    for p, _v, _iv in main:
        n_sc = max(len(p.scored), 1)
        grp: dict[str, list[A.Row]] = defaultdict(list)
        for r in p.scored:
            grp[r.f.situation].append(r)
        items = sorted(grp.items(), key=lambda kv: -abs(sum(r.d for r in kv[1])))[:TOP]
        L += [f"### {p.a} 對 {p.b}{'（停損）' if id(p) in stop_ids else ''}", "",
              "| 局面 | 可比的牌 | 每遇一次 | 兩桌都沒【預】 | 每遇一次（沒【預】） | 有【預】的牌的貢獻 | 提醒 |",
              "| --- | ---: | ---: | ---: | ---: | ---: | --- |"]
        for sit, g in items:
            allm = sum(r.d for r in g) / len(g)
            clean = [r.d for r in g if not (r.pre_a or r.pre_b)]
            pre_sum = sum(r.d for r in g if r.pre_a or r.pre_b)
            if len(clean) >= MIN_N:
                cm = sum(clean) / len(clean)
                flag = "⚠" if cm * allm < 0 else ""
                cms = f"{cm:+.2f}"
            else:
                flag, cms = "—", "—"
            L.append(f"| {sit} | {len(g):,} | {allm:+.2f} | {len(clean):,} | {cms} "
                     f"| {24 * pre_sum / n_sc:+.3f} | {flag} |")
        L.append("")

    # ---- 6 coverage (SYS-05)
    L += ["## 覆蓋（SYS-05）", "",
          f"每個局面兩套各自可評的比例；差超過 {COVER_GAP:.0%} 標 ⚠。只列佔全部 1% 以上的局面。", ""]
    by_sit: dict[str, list[dict]] = defaultdict(list)
    for bd in boards:
        by_sit[feats[bd["i"]].situation].append(bd)
    for p, _v, _iv in main:
        L += [f"### {p.a} 對 {p.b}", "",
              f"| 局面 | 牌數 | {p.a} 可評 | {p.b} 可評 | 兩桌都可評 | 提醒 |",
              "| --- | ---: | ---: | ---: | ---: | --- |"]
        rows = []
        for sit, bds in by_sit.items():
            if len(bds) < 0.01 * n:
                continue
            ra = sum(bd["t"][p.a]["score"] is not None for bd in bds) / len(bds)
            rb = sum(bd["t"][p.b]["score"] is not None for bd in bds) / len(bds)
            both = sum(bd["t"][p.a]["score"] is not None and bd["t"][p.b]["score"] is not None
                       for bd in bds) / len(bds)
            rows.append((abs(ra - rb), sit, len(bds), ra, rb, both))
        for gap, sit, c, ra, rb, both in sorted(rows, reverse=True)[:TOP]:
            L.append(f"| {sit} | {c:,} | {_pct(ra)} | {_pct(rb)} | {_pct(both)} "
                     f"| {'⚠' if gap > COVER_GAP else ''} |")
        L.append("")

    # ---- 7 strengths (SYS-04)
    L += ["## 強弱表（SYS-04）", "",
          ("依局面（看牌、不看叫品）分類。依貢獻的**絕對值**排序並保留正負，弱項不會被濾掉。"
          "「貢獻」= 這一類的差加總換算成每 24 副；分類互不重疊，同一張表內可相加。"
          "正值 = B 好。"), ""]
    for p, _v, _iv in main:
        ct = class_table(p.rows, lambda r: r.f.situation, n, rng)
        L += [f"### {p.a} 對 {p.b}（共比了 {len(ct)} 個局面）"
              + ("（停損：不判讀，只當找缺口的線索）" if id(p) in stop_ids else ""),
              "", "**依貢獻排序**", ""]
        _class_rows(L, sorted(ct, key=lambda c: -abs(c["contrib"]))[:TOP], "局面")
        hurt = [c for c in ct if c["scored"] >= MIN_N]
        L += ["", f"**每遇一次差很多**（至少 {MIN_N} 副可比）", ""]
        _class_rows(L, sorted(hurt, key=lambda c: -abs(c["mean"]))[:8], "局面")
        common = [c for c in ct if c["share"] >= COMMON and abs(c["mean"]) <= 1.0]
        L += ["", f"**常見但單次小**（佔 {COMMON:.0%} 以上、每遇一次 1 IMP 以內）", ""]
        _class_rows(L, sorted(common, key=lambda c: -abs(c["contrib"]))[:8], "局面")
        L.append("")

    # ---- 8 other views
    L += ["## 其他分法", "", "每張表各自相加等於總數；不同的表彼此重疊，不能相加。", ""]
    views = (("南北聯手點力 × 配合", lambda r: f"{r.f.ns_hcp} {r.f.fit}"),
             ("分類那一手的座位", lambda r: f"第 {r.f.seat} 家" if r.f.who != "都弱" else A.WEAK),
             ("身價（南北看）", lambda r: {"none": "雙無", "us": "我方有", "them": "對方有",
                                         "both": "雙有"}[r.f.vul]),
             ("合約怎麼不同", lambda r: r.out or "不可比"))
    for p, _v, _iv in main:
        L += [f"### {p.a} 對 {p.b}", ""]
        for title, key in views:
            ct = class_table(p.rows, key, n, rng)
            L += [f"**{title}**（{len(ct)} 類）", ""]
            _class_rows(L, sorted(ct, key=lambda c: -abs(c["contrib"]))[:TOP], "類")
            L.append("")

    # ---- 9 first divergences (SYS-03)
    L += ["## 第一個分歧（SYS-03）", "", "兩桌叫序第一個不同的地方：在本方第幾叫、之前的叫序、兩邊各叫什麼。", ""]
    for p, _v, _iv in main:
        pos = Counter(r.div[0] for r in p.rows if r.div)
        tot = sum(pos.values()) or 1
        L += [f"### {p.a} 對 {p.b}", "",
              "本方第幾叫開始不同：" + "、".join(f"第 {k} 叫 {v / tot:.0%}" for k, v in sorted(pos.items())[:6]),
              "", f"| 之前的叫序 | {p.a} | {p.b} | 牌數 | 平均差（IMP） | 對每 24 副的貢獻 |",
              "| --- | --- | --- | ---: | ---: | ---: |"]
        grp: dict[tuple, list[A.Row]] = defaultdict(list)
        for r in p.rows:
            if r.div:
                grp[r.div[1:]].append(r)
        n_sc = max(len(p.scored), 1)
        items = []
        for k, g in grp.items():
            v = [r.d for r in g if r.d is not None]
            items.append((abs(sum(v)), k, len(g), (sum(v) / len(v)) if v else 0.0, 24 * sum(v) / n_sc))
        for _, (pref, ca, cb), c, mean, con in sorted(items, reverse=True)[:TOP]:
            L.append(f"| {calls(pref)} | {call(ca)} | {call(cb)} | {c:,} | {mean:+.2f} | {con:+.3f} |")
        L.append("")

    # ---- 10 examples (SYS-06)
    L += ["## 牌例（SYS-06）", "", "強弱表前幾個局面，各給 B 贏最多與輸最多的一副；只有單一方向時照實列出。", ""]
    for p, _v, _iv in main:
        ct = class_table(p.rows, lambda r: r.f.situation, n, rng)
        L += [f"### {p.a} 對 {p.b}", "", ("| 局面 | 方向 | 牌號 | 發牌／身價 | "
              f"{p.a} 叫序 | {p.a} 合約 | {p.b} 叫序 | {p.b} 合約 | IMP |"),
              "| --- | --- | ---: | --- | --- | --- | --- | --- | ---: |"]
        bi = {bd["i"]: bd for bd in boards}
        for c in sorted(ct, key=lambda c: -abs(c["contrib"]))[:6]:
            g = [r for r in p.rows if r.f.situation == c["key"] and r.d]
            pos = sorted((r for r in g if r.d > 0), key=lambda r: -r.d)
            neg = sorted((r for r in g if r.d < 0), key=lambda r: r.d)
            for lab, lst in (("B 贏", pos), ("B 輸", neg)):
                if not lst:
                    L.append(f"| {c['key']} | {lab} | — | — | 沒有這個方向的牌 | | | | 0 |")
                    continue
                r = lst[0]
                bd = bi[r.i]
                ta, tb = bd["t"][p.a], bd["t"][p.b]
                L.append(f"| {c['key']} | {lab}（{len(lst)} 副） | {r.i} | {bd['dealer']}／{bd['vul']} "
                         f"| {calls(ta['calls'])} | {contract(ta['contract'])} "
                         f"| {calls(tb['calls'])} | {contract(tb['contract'])} | {r.d:+d} |")
        L.append("")
    return "\n".join(L) + "\n"


def show(meta: dict[str, Any], board: dict[str, Any]) -> str:
    """One board, every system's table (for teaching and checking, AT-06)."""
    from tcwsim.engine.hand import parse_deal
    hands = parse_deal(board["pbn"])
    f = A.features(board["pbn"], board["dealer"], board["vul"])
    L = [(f"牌號 {board['i']}：{board['dealer']} 發牌，身價 {board['vul']}；局面「{f.situation}」"
         f"（南北 {f.ns_hcp} 點，{f.fit}）"), ""]
    for s in "NESW":
        h = hands[s]
        L.append(f"{s}  " + " ".join(f"{SYM[x]}{h.suits[x] or '—'}" for x in "SHDC")
                 + f"  （{h.hcp}）")
    L.append("")
    for k in meta["fingerprint"]["systems"]:
        t = board["t"][k]
        sc = "不可評：" + t["reason"] if t["score"] is None else f"{t['score']:+d}"
        L.append(f"{k}：{calls(t['calls'])} → {contract(t['contract'])}，南北 {sc}")
        for rule, lay, st in zip(t["rules"], t["layers"], t["status"]):
            src = {"n": "定義檔", "p": "沒寫而 Pass", "f": "收尾補叫"}[lay]
            L.append(f"    {src} {rule} {st}")
    return "\n".join(L) + "\n"
