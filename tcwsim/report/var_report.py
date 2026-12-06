"""Full report of a variant study (plan R1-10, PRD §10, RPT-01..07).

Sections, in the PRD's order: conclusion (decision rule v1), header, main table,
funnel and quality, default-rule impact, breakdown, non-IMP numbers, examples,
validation, limits, decisions for the partnership. Every number comes from the
result (``run_var.VarResult``); the caller supplies only the text that is not data
(question, versions, validation lines, limits, open decisions).

Also writes the review sheet (30 boards drawn by sign of the result with a fixed
seed) and creates ``notes.md`` for human reading once; it is never overwritten.
"""

from __future__ import annotations

import random
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from tcwsim.bidding.auction import Auction
from tcwsim.experiment.run_var import ALL, VarResult
from tcwsim.io.research import pbn_research, research_file
from tcwsim.report import records as R
from tcwsim.stats import decide as D
from tcwsim.stats.freq_ci import missing_summary

PRESET = "預"


@dataclass
class Header:
    title: str
    question: str
    definitions: dict[str, str]           # arm -> hash
    opponents: str
    opponents_status: str = "暫定，待搭檔審閱"
    scoring: str = "IMP，南北觀點，四種身價等權平均"
    seeds: dict[str, int] = field(default_factory=dict)
    command: str = ""
    status: str = "內部試算"
    hypothesis: str = ""


@dataclass
class Standards:
    primary: str
    delta: float                          # smallest effect worth changing (per 24)
    target_half: float | None = None
    rule: str = D.RULE_VERSION            # decision rule (v1, v2)


BREAKDOWN_KEYS = ("M", "resp", "vul")


def _styles(res: VarResult, layer: str) -> list[str]:
    return sorted({st for (_, la, st) in res.cells if la == layer})


def _pairs(res: VarResult, cand: str, layer: str, style: str) -> list[R.PairBoard]:
    return [p for p in res.pairs if (p.cand, p.layer, p.style) == (cand, layer, style)]


def _tables(res: VarResult) -> dict[tuple, R.TableRun]:
    return {(t.arm, t.layer, t.style, t.board_id, t.vul): t for t in res.tables}


def _touched_preset(t: R.TableRun | None) -> bool:
    return bool(t) and any(c.status == PRESET and c.seat in "NS" for c in t.trace)


def _auction(calls: list[str]) -> list[str]:
    a = Auction(dealer="N")
    a.calls = list(calls)
    return a.table()


# ------------------------------------------------------------------ sections
def conclusion(res: VarResult, cand: str, st: Standards, sensitivity=None, holdout=None
               ) -> D.Decision:
    """``res`` is the main sample; ``holdout`` another batch, checked style by style."""
    styles = {s: res.per24(cand, st.primary, s) for s in _styles(res, st.primary)}
    styles = {k: v for k, v in styles.items() if v is not None}
    sens = None
    if sensitivity:
        sens = {name: {s: r.per24(cand, st.primary, s) for s in _styles(r, st.primary)}
                for name, r in sensitivity.items()}
    hold = None
    if holdout is not None:
        hold = {s: holdout.per24(cand, st.primary, s) for s in _styles(holdout, st.primary)}
        hold = {k: v for k, v in hold.items() if v is not None} or None
    missing = {}
    for s in styles:
        ps = _pairs(res, cand, st.primary, s)
        if ps:
            m = missing_summary(ps)
            if m.complete < m.total:
                missing[s] = (m.lo, m.hi)
    return D.decide(styles, st.delta, st.target_half, sens, hold, missing or None, st.rule)


def holdout_table(main: VarResult, holdout: VarResult, cand: str, st: Standards) -> list[str]:
    """Main sample against the holdout batch, one row per opponent style."""
    rows = [f"| 風格 | 主跑 | 保留批次 | 方向一致 | 保留批次達門檻（{st.delta}） |",
            "| --- | --- | --- | --- | --- |"]
    for s in _styles(main, st.primary):
        a, b = main.per24(cand, st.primary, s), holdout.per24(cand, st.primary, s)
        if a is None or b is None:
            continue
        same = "是" if (a.est > 0) == (b.est > 0) else "**否**"
        reach = ("是（整個區間）" if (b.lo >= st.delta if b.est > 0 else b.hi <= -st.delta)
                 else "點估計達到" if abs(b.est) >= st.delta else "**否**")
        rows.append(f"| {s} | {a.est:+.4f}（{a.lo:+.4f}～{a.hi:+.4f}） | "
                    f"{b.est:+.4f}（{b.lo:+.4f}～{b.hi:+.4f}） | {same} | {reach} |")
    return rows


def small_note(d: D.Decision, delta: float) -> list[str]:
    """C1 (2026-12-05): 「略好」 rests on a point estimate below the threshold."""
    if not d.sentence.endswith((D.CAND_SMALL, D.BASE_SMALL)):
        return []
    return [(f"  - 「略好」只看點估計：點估計低於值得改的門檻（每 24 副 {delta}），"
             "區間可能跨過 0，不代表方向已經確定")]


def missing_lines(res: VarResult, cand: str, layer: str) -> list[str]:
    """RPT-04: what the unscored boards could do to the mean (each unknown cell ±24)."""
    out = []
    for s in _styles(res, layer):
        ps = _pairs(res, cand, layer, s)
        if not ps:
            continue
        m = missing_summary(ps)
        if m.complete == m.total:
            continue
        cross = m.lo < 0 < m.hi
        out.append(f"  - {s}：{m.total - m.complete:,}／{m.total:,} 副未完整評分。完整副平均 "
                   f"{m.complete_mean:+.3f}；全體平均的界限 {m.lo:+.3f}～{m.hi:+.3f}（每次發生）"
                   + ("。**界限跨過 0：上面的結論只代表已評分的牌**" if cross else ""))
    return out


def funnel(res: VarResult, cand: str, layer: str, style: str) -> list[str]:
    ps = _pairs(res, cand, layer, style)
    cell = res.cells[(cand, layer, style)]
    a_ok = b_ok = both_bad = 0
    for p in ps:
        a = all(c.base_state != R.UNSCORABLE for c in p.cells)
        b = all(c.cand_state != R.UNSCORABLE for c in p.cells)
        a_ok += a and not b
        b_ok += b and not a
        both_bad += not a and not b
    done = [p.d_mean for p in ps if p.complete]
    win = sum(v > 0 for v in done)
    lose = sum(v < 0 for v in done)
    return [(f"| {cand} | {layer} | {style} | {res.n_natural or '—'} | {cell.O:,} | "
            f"{cell.first_diff:,} | {len(done):,} | {a_ok:,} | {b_ok:,} | {both_bad:,} | "
            f"{win:,} / {len(done) - win - lose:,} / {lose:,} |")]


def quality(res: VarResult) -> list[str]:
    reasons: Counter = Counter()
    coerced: Counter = Counter()
    for t in res.tables:
        if t.state == R.UNSCORABLE:
            reasons[(t.arm, t.reason)] += 1
        coerced[t.arm] += sum(c.disposition == "coerced_pass" for c in t.trace)
    rows = ["| 版本 | 不可評分原因 | 桌數 |", "| --- | --- | ---: |"]
    rows += [f"| {a} | {r} | {n:,} |" for (a, r), n in sorted(reasons.items())] or \
        ["| — | — | 0 |"]
    if any(coerced.values()):
        rows += ["", "舊模式把非法叫品改成 Pass 的次數：" +
                 "、".join(f"{a} {n:,}" for a, n in coerced.items() if n)]
    return rows


def hit_rate(res: VarResult) -> list[str]:
    """Share of tables that pass through a preset (預) rule, and share of rules used."""
    rows = ["| 版本 | 經過【預】的桌比例 | 用到的規則中【預】的比例 |", "| --- | ---: | ---: |"]
    for arm in sorted({t.arm for t in res.tables}):
        ts = [t for t in res.tables if t.arm == arm and t.trace]
        if not ts:
            continue
        hit = sum(_touched_preset(t) for t in ts)
        used = {(c.rule_id, c.status) for t in ts for c in t.trace
                if c.layer == "node" and c.seat in "NS"}
        pre = sum(s == PRESET for _, s in used)
        rows.append(f"| {arm} | {hit / len(ts):.1%}（{hit:,}/{len(ts):,}） | "
                    f"{pre / len(used):.1%}（{pre}/{len(used)}） |" if used else f"| {arm} | — | — |")
    return rows


def preset_impact(res: VarResult, cand: str, layer: str, style: str) -> list[str]:
    tab = _tables(res)
    cells: dict[str, list[float]] = {k: [] for k in ("都沒有", "只基準", "只候選", "都有")}
    for p in _pairs(res, cand, layer, style):
        if not p.complete:
            continue
        a = any(_touched_preset(tab.get(("base", layer, style, p.board_id, v))) for v in R.VULS)
        b = any(_touched_preset(tab.get((cand, layer, style, p.board_id, v))) for v in R.VULS)
        if p.tags.get("proven"):
            b = a
        cells[{(False, False): "都沒有", (True, False): "只基準", (False, True): "只候選",
               (True, True): "都有"}[(a, b)]].append(p.d_mean)
    rows = ["| 經過【預】 | 副數 | 正貢獻 | 負貢獻 | 每 24 副 |", "| --- | ---: | ---: | ---: | ---: |"]
    for k, v in cells.items():
        p24 = f"{24 * sum(v) / res.n_natural:+.3f}" if res.n_natural and v else "—"
        rows.append(f"| {k} | {len(v):,} | {sum(x for x in v if x > 0):+.1f} | "
                    f"{sum(x for x in v if x < 0):+.1f} | {p24} |")
    return rows


def breakdown(res: VarResult, cand: str, layer: str, style: str, key: str) -> list[str]:
    """Boards grouped by a tag (``M``, ``resp``) or by vulnerability (``vul``: each
    row as if every board were played at that vulnerability)."""
    if key not in BREAKDOWN_KEYS:
        raise ValueError(f"細分不支援 {key!r}（可用：{'、'.join(BREAKDOWN_KEYS)}）")
    groups: dict[str, list[float]] = {}
    for p in _pairs(res, cand, layer, style):
        if not p.complete:
            continue
        if key == "vul":
            for c in p.cells:
                groups.setdefault(c.vul, []).append(c.d)
        else:
            groups.setdefault(str(p.tags.get(key, "?")), []).append(p.d_mean)
    order = list(R.VULS) if key == "vul" else sorted(groups)
    rows = [f"| {key} | 副數 | 平均 | 每 24 副 |", "| --- | ---: | ---: | ---: |"]
    for g in order:
        v = groups.get(g)
        if not v:
            continue
        p24 = f"{24 * sum(v) / res.n_natural:+.3f}" if res.n_natural else "—"
        rows.append(f"| {g} | {len(v):,} | {sum(v) / len(v):+.3f} | {p24} |")
    if key == "vul":
        rows.append("")
        rows.append("（每列換算成「全部牌都是這個身價」；四列平均等於主表）")
    return rows


def non_imp(res: VarResult, cand: str, layer: str, style: str) -> list[str]:
    tab = _tables(res)
    stats = {arm: Counter() for arm in ("base", cand)}
    entry = Counter()
    for p in _pairs(res, cand, layer, style):
        for v in R.VULS:
            pair = []
            for arm in ("base", cand):
                t = tab.get((arm if not (arm == cand and p.tags.get("proven")) else "base",
                             layer, style, p.board_id, v))
                if t is None or not t.scorable:
                    pair.append(None)
                    continue
                s = stats[arm]
                s["tables"] += 1
                ew = any(c.seat in "EW" and c.call != "P" for c in t.trace)
                pair.append(ew)
                if t.contract and t.declarer in "NS":
                    s["ns"] += 1
                    lv = int(t.contract[0])
                    made = t.tricks is not None and t.tricks >= lv + 6
                    s["made"] += made
                    s["doubled"] += t.doubled > 0
                    s["too_high"] += not made
                    s["missed_slam"] += (t.tricks or 0) >= 12 and lv < 6
            if None not in pair:
                entry[tuple(pair)] += 1
    rows = ["| 項目 | 基準 | 候選 |", "| --- | ---: | ---: |"]
    for k, name in (("made", "南北做成"), ("doubled", "南北被加倍"), ("too_high", "南北宕"),
                    ("missed_slam", "可成滿貫卻停在局以下")):
        a, b = stats["base"], stats[cand]
        rows.append(f"| {name}（占南北主打） | {a[k] / max(a['ns'], 1):.1%} | "
                    f"{b[k] / max(b['ns'], 1):.1%} |")
    rows += ["", "對手加入（同一副同一身價，兩桌比較）：", "",
             "| | 候選：對手有叫 | 候選：對手沒叫 |", "| --- | ---: | ---: |",
             f"| 基準：對手有叫 | {entry[(True, True)]:,} | {entry[(True, False)]:,} |",
             f"| 基準：對手沒叫 | {entry[(False, True)]:,} | {entry[(False, False)]:,} |"]
    return rows


def examples(res: VarResult, cand: str, layer: str, style: str, folder: str = "結果資料夾"
             ) -> tuple[list[str], list[str]]:
    """A gain and a loss (largest |d|), both tables; plus PBN games of them."""
    tab = _tables(res)
    ps = [p for p in _pairs(res, cand, layer, style) if p.complete and p.d_mean]
    lines, games = [], []
    for name, pick in (("得分", max), ("失分", min)):
        side = [p for p in ps if (p.d_mean > 0) == (name == "得分")]
        if not side:
            continue
        p = pick(side, key=lambda x: (x.d_mean, x.board_id))
        cell = max(p.cells, key=lambda c: abs(c.d or 0))
        a = tab.get(("base", layer, style, p.board_id, cell.vul))
        b = tab.get((cand if not p.tags.get("proven") else "base", layer, style, p.board_id,
                     cell.vul))
        if a is None or b is None:
            continue
        lines += [(f"#### {name}：牌號 {p.board_id}（四身價平均 {p.d_mean:+.2f}；"
                  f"下表為差最大的身價 {cell.vul}，{cell.d:+d} IMP）"), "",
                  "先叫家：北；開叫家：北；身價：" +
                  {"none": "雙無", "NS": "南北", "EW": "東西", "both": "雙有"}[cell.vul], "",
                  f"基準：{a.contract or '流局'} {a.declarer}，南北 {a.ns_score}", "",
                  *_auction(a.calls), "",
                  f"候選 {cand}：{b.contract or '流局'} {b.declarer}，南北 {b.ns_score}", "",
                  *_auction(b.calls), "",
                  f"重演：`tcwsim show {folder} {p.board_id} --cand {cand} --layer {layer}"
                  + (f" --style {style}`" if style != ALL else "`"), ""]
        for t, room in ((a, "Open"), (b, "Closed")):
            games.append(pbn_research(
                event=res.experiment or "tcwsim", board=p.board_id, deal=res.deals[p.board_id],
                dealer="N", vul=cell.vul, calls=t.calls, contract=t.contract,
                declarer=t.declarer, tricks=t.tricks, table=room,
                note=f"{'base' if room == 'Open' else cand} {layer}/{style}"))
    return lines or ["（沒有非零的牌）"], games


# ------------------------------------------------------------------ whole report
def render(res: VarResult, cands: list[str], layers: list[str], header: Header,
           st: Standards, *, sensitivity: dict[str, VarResult] | None = None,
           holdout: VarResult | None = None, validation: list[str] = (),
           limits: list[str] = (), decisions: list[str] = (), folder: str = "結果資料夾",
           breakdown_keys: tuple[str, ...] = ("M", "resp"),
           main: VarResult | None = None) -> tuple[str, str]:
    """(report markdown, PBN text of the examples).

    ``holdout``: a holdout batch for the conclusion of ``res`` (the main sample).
    ``main``: ``res`` is itself the holdout batch; the conclusion is the main sample's,
    checked against ``res`` style by style, with a comparison table."""
    from tcwsim.experiment.run_var import main_table

    for k in breakdown_keys:
        if k not in BREAKDOWN_KEYS:
            raise ValueError(f"細分不支援 {k!r}（可用：{'、'.join(BREAKDOWN_KEYS)}）")
    out: list[str] = [f"# {header.title}", ""]
    out += ["## 1. 結論", ""]
    if main is not None:
        out += ["結論以主跑為準，逐風格對照這個保留批次。", ""]
    decisions_made = {}
    for c in cands:
        d = (conclusion(main, c, st, sensitivity, res) if main is not None
             else conclusion(res, c, st, sensitivity, holdout))
        decisions_made[c] = d
        out.append(f"- **{c}**：{d.sentence}（方向 {d.direction}；大小 {d.size}；精度 {d.precision}；"
                   f"穩定性 {d.stability}；判讀規則 {d.rule}）")
        out += [f"  - {n}" for n in d.notes]
        out += small_note(d, st.delta)
        out += missing_lines(main if main is not None else res, c, st.primary)
    pair = (main, res) if main is not None else (res, holdout) if holdout is not None else None
    if pair:
        for c in cands:
            out += ["", f"主跑與保留批次（{c}／{st.primary}，每 24 副）：", "",
                    *holdout_table(pair[0], pair[1], c, st)]
    out += ["", "## 2. 抬頭", "",
            f"- 問題：{header.question}",
            *([f"- 假設（事前寫下）：{header.hypothesis}"] if header.hypothesis else []),
            "- 版本：" + "、".join(f"{k} `{v[:12]}`" for k, v in header.definitions.items()),
            f"- 對手規則：{header.opponents}（{header.opponents_status}）",
            f"- 計分：{header.scoring}",
            f"- 自然副數 N：{res.n_natural or '—'}；種子：" +
            ("、".join(f"{k} {v}" for k, v in header.seeds.items()) or "—"),
            f"- 模式：{res.mode}；加速：{res.shortcut}",
            f"- 重現：`{header.command or '—'}`",
            f"- 狀態：**{header.status}**", ""]
    out += ["## 3. 主表", "", main_table(res, cands, layers, sorted(
        {s for (_, la, s) in res.cells if la != "quiet"})), "",
        f"主要層：{st.primary}；值得改的門檻：每 24 副 {st.delta}", ""]
    for c, d in decisions_made.items():
        out += [f"判讀四欄（{c}）：", "", "| 風格 | 分類 |", "| --- | --- |",
                *(f"| {k} | {v} |" for k, v in d.classes.items()), ""]
    out += ["## 4. 漏斗與品質", "",
            ("| 候選 | 層 | 風格 | N | O | D（實際首次分歧） | P（兩桌都完整） | 只基準完成 | 只候選完成 | "
            "都沒完成 | 得／平／失 |"),
            "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |"]
    for c in cands:
        for la in layers:
            for s in _styles(res, la):
                out += funnel(res, c, la, s)
    out += ["", *quality(res), "", "規則命中率（候選只計實際叫牌的桌；已證相同的牌沿用基準桌，不重複計）：",
            "", *hit_rate(res), ""]
    out += ["## 5. 預設影響", ""]
    for c in cands:
        for s in _styles(res, st.primary):
            out += [f"{c}／{st.primary}／{s}：", "", *preset_impact(res, c, st.primary, s), ""]
    out += ["## 6. 細分", ""]
    for c in cands:
        for s in _styles(res, st.primary):
            for key in breakdown_keys:
                out += [f"{c}／{st.primary}／{s}，依 {key}：", "",
                        *breakdown(res, c, st.primary, s, key), ""]
    out += ["## 7. 非 IMP 數字", ""]
    for c in cands:
        s = _styles(res, st.primary)[0]
        out += [f"{c}／{st.primary}／{s}：", "", *non_imp(res, c, st.primary, s), ""]
    out += ["## 8. 牌例", ""]
    pbn_games: list[str] = []
    for c in cands:
        s = _styles(res, st.primary)[0]
        lines, games = examples(res, c, st.primary, s, folder)
        out += [f"### {c}／{st.primary}／{s}", "", *lines]
        pbn_games += games
    out += ["## 9. 驗證", "", *(f"- {v}" for v in validation or ["（未提供）"]), ""]
    out += ["## 10. 限制", "", *(f"- {v}" for v in limits or ["（未提供）"]), ""]
    out += ["## 11. 要你決定的事", "", *(f"- {v}" for v in decisions or ["（無）"]), "",
            "人工判讀另存於 [`notes.md`](notes.md)；重產報告不會覆寫它。", ""]
    return "\n".join(out), research_file(pbn_games)


def review_sheet(res: VarResult, cand: str, layer: str, style: str, n: int = 30,
                 seed: int = 1) -> tuple[str, list[str]]:
    """Boards drawn by sign (gain / loss / zero, a third each when possible)."""
    tab = _tables(res)
    ps = [p for p in _pairs(res, cand, layer, style) if p.complete]
    groups = {"得": [p for p in ps if p.d_mean > 0], "失": [p for p in ps if p.d_mean < 0],
              "平": [p for p in ps if p.d_mean == 0 and p.first_diff is not None]}
    rng = random.Random(seed)
    picked: list[tuple[str, R.PairBoard]] = []
    share = {k: n // 3 for k in groups}
    for k, g in groups.items():
        rng.shuffle(g)
        picked += [(k, p) for p in sorted(g[:share[k]], key=lambda x: x.board_id)]
    lines = [f"# 審閱檔：{cand}／{layer}／{style}", "",
             f"抽樣規則：依得、失、平（有分歧的平手）分層，各至多 {n // 3} 副，種子 {seed}。"
             f"實際：" + "、".join(f"{k} {sum(1 for x, _ in picked if x == k)}" for k in groups),
             ""]
    for k, p in picked:
        cell = max(p.cells, key=lambda c: abs(c.d or 0))
        a = tab.get(("base", layer, style, p.board_id, cell.vul))
        b = tab.get((cand, layer, style, p.board_id, cell.vul)) or a
        if a is None:
            continue
        lines += [f"## {k}　牌號 {p.board_id}　平均 {p.d_mean:+.2f}（{cell.vul} {cell.d:+d}）", "",
                  f"基準：{a.contract or '流局'} {a.declarer}", "", *_auction(a.calls), "",
                  f"候選：{b.contract or '流局'} {b.declarer}", "", *_auction(b.calls), "",
                  "判讀：", ""]
    return "\n".join(lines), [p.board_id for _, p in picked]


def write(folder, report_md: str, pbn: str, review_md: str, review_ids: list[str],
          batch: str, opponents: str) -> None:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "report-full.md").write_text(report_md, encoding="utf-8")
    (folder / "examples.pbn").write_text(pbn, encoding="utf-8")
    (folder / "review.md").write_text(review_md, encoding="utf-8")
    notes = folder / "notes.md"
    if not notes.exists():
        notes.write_text("# 人工判讀\n\n"
                         f"- 結果批次：{batch}\n- 對手規則：{opponents}\n"
                         f"- 審閱牌號：{', '.join(review_ids)}\n- 作者：\n- 日期：\n\n"
                         "（重產報告不會覆寫這個檔。規則改版後沿用時，請在此註明差異。）\n",
                         encoding="utf-8")
