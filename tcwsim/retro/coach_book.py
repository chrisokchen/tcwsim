"""P2 coach book (教練解答本): the reverse side of each question card, plus an
appendix of every board. Facts are marked by source: 原表 (the workbook), 計算
(double dummy / scoring code), 條件試算 (a stated replacement, nothing predicted)."""

from __future__ import annotations

import random
from pathlib import Path

from tcwsim.dd.solver import STRAINS, dd_tables
from tcwsim.retro.coach import (
    Families,
    alternative,
    families,
    lead_sensitive,
    lead_summary,
    level_alternatives,
    same_contract,
)
from tcwsim.retro.event import Event, PairBoard
from tcwsim.retro.pack import SEAT_ZH, Candidate, board_head, hand_text
from tcwsim.retro.scoring import IMP, Scoring

ROLE = {True: "做莊", False: "防守", None: "—"}


def _first(text: str) -> str:
    return text.split()[0] if text.strip() else "（無）"


def _dash(v: int | None) -> str:
    return "—" if v is None else str(v)


def _fmt(v: float | None) -> str:
    return "—" if v is None else f"{v:+.1f}".replace(".0", "")


NO_DEAL = "缺牌圖（原表牌張不足 52 張或有誤），雙明手相關各項無法計算"


def board_section(pb: PairBoard, dd: dict | None, fam: Families | None, title: str,
                  sim: list[str] | None = None, scoring: Scoring = IMP) -> list[str]:
    """``dd`` and ``fam`` are None when the deal is incomplete: the rest still shows."""
    x = pb.line
    hands = x.src.deal.hands
    other = "C" if pb.room == "O" else "O"
    lines = [f"## {title}：{board_head(pb)}", "",
             (f"- 我方 {pb.direction}，坐{'開' if pb.room == 'O' else '閉'}室；本桌 "
             f"{_first(pb.result.text)}（{ROLE[pb.declared]}），另一室 "
             f"{_first(x.room_result(other).text)}【原表】"),
             f"- {scoring.team_text(x.team_raw)}；本桌對場 {pb.field_imp:+d} IMP（Mean 南北 "
             f"{x.mean_ns}）【原表】" if x.status == "normal" and x.team_raw is not None
             and pb.field_imp is not None else "- 團隊／本桌對場：無（調整或缺桌）",
             "", "| 家 | 牌 |", "| --- | --- |",
             *(f"| {SEAT_ZH[s]} | {hand_text(hands[s])} |" for s in "NESW"), ""]
    # field
    total = sum(n for _, _, n in x.freq_ns)
    lines += [f"**全場分布**（全場 {total} 桌，南北分數）【原表】：" + "；".join(
        f"{_first(q.text)} {ns if ns is not None else '—'} ×{n}" for q, ns, n in x.freq_ns), ""]
    # two comparisons
    alts = level_alternatives(pb) if pb.declared else []  # only our own contract
    if alts:
        unit = scoring.unit or "（計分未知）"
        lines += ["**同莊家、同花色、同墩數，只換階數**【條件試算；另一室固定為實際結果】", "",
                  ("| 本室改成 | 我方分數 | 直接比實際（只看本室 IMP） "
                  f"| 固定另一室的團隊{unit} | 較實際團隊 |"),
                  "| --- | ---: | ---: | ---: | ---: |"]
        for t in [pb.result.text.split()[0], *alts]:
            a = alternative(pb, t, scoring)
            lines.append(f"| {t} | {a.own_score} | {a.direct_imp:+d} | "
                         f"{scoring.fmt(a.team_value, signed=False)} | "
                         f"{'—' if a.team_change is None else f'{a.team_change:+g}'} |")
        lines += ["", ("兩欄都有用：前者是兩個合約直接比，後者是固定隊友那桌後，團隊實際會差多少。"
                  "這不預測改叫後對手的反應。"), ""]
    sc = same_contract(pb)
    if sc.tables:
        lines += [f"**和同約桌比**（{sc.scope}，排除本桌，{sc.tables} 桌："
                  + "、".join(f"{k}×{v}" for k, v in sc.spread.items())
                  + f"）【計算】：同約對場基準 {_fmt(sc.baseline)}，"
                  f"本桌與同約桌差額 {_fmt(sc.diff)}。"
                  "差額分不出是莊家、首攻還是對方防守造成的。", ""]
    else:
        lines += ["**和同約桌比**：無場上基準。", ""]
    if dd is None or fam is None:
        return lines + [f"**雙明手、逐張首攻、局面家族**：{NO_DEAL}。", "",
                        "**決策品質**：未定（等兩人分開補出關鍵叫品、可選行動與賽日約定）。", ""]
    lines += ["**雙明手**（♣ ♦ ♥ ♠ NT）：原表 " + " ".join(
        f"{s}:{','.join('~' if v is None else str(v) for v in x.src.deal.dd_sheet.get(s, []))}"
        for s in "NESW") + "【原表；~ 是缺值】；計算 " + " ".join(
        f"{s}:{','.join(str(dd[s][st]) for st in STRAINS)}" for s in "NESW") + "【計算】", ""]
    if sim:
        lines += sim
    if pb.declared is False:
        lines += [f"**逐張首攻**【計算，雙明手；不能直接評首攻對錯】：{lead_summary(pb)}", ""]
    lines += [f"**局面家族**【預設定義】：{'、'.join(fam.labels)}",
              f"- 牌張特徵：{fam.cards}", f"- 雙明手潛力：{fam.potential}",
              "- 實際發生的決策：待兩人補記叫序後填", *(f"- {n}" for n in fam.notes), "",
              "**決策品質**：未定（等兩人分開補出關鍵叫品、可選行動與賽日約定）。", ""]
    return lines


def write_coach_book(ev: Event, names: tuple[str, str], pbs: list[PairBoard],
                     picks: list[Candidate], extras: list[PairBoard], out: Path,
                     seed: int = 20261208, sim_n: int = 0) -> Path:
    """``sim_n`` > 0 adds the two-hand simulation (P3) to boards we declared, run with
    ``seed`` and ``seed + 1``; the samples are saved under ``out/sim``."""
    ok = [pb.line.src.deal.card_count == 52 and not pb.line.src.deal.problems for pb in pbs]
    solved = iter(dd_tables([pb.line.src.deal.pbn_deal() for pb, k in zip(pbs, ok) if k]))
    dd = {id(pb): next(solved) for pb, k in zip(pbs, ok) if k}
    fam = {id(pb): families(pb, dd[id(pb)]) for pb in pbs if id(pb) in dd}
    chosen = {(c.rb) for c in picks} | {(p.line.round, p.line.board) for p in extras}
    from tcwsim.retro.pack import candidates

    sc = ev.scoring
    cands = candidates(pbs, sc)
    flagged = {c.rb for cs in cands.values() for c in cs}
    plain = [pb for pb in pbs if (pb.line.round, pb.line.board) not in flagged | chosen
             and pb.line.status == "normal" and id(pb) in dd]
    sample = random.Random(seed).choice(plain) if plain else None
    lines = [f"# {ev.name}　教練解答本（{' '.join(names)}）", "",
             ("只給教練準備會談用。每項標來源：【原表】成績檔；【計算】雙明手或計分程式；"
             "【條件試算】寫明的替換，不預測對手反應；【預設定義】§4.6 局面家族。"
             "這裡不判定決策品質。"), ""]
    def sim_of(pb: PairBoard) -> list[str] | None:
        if not sim_n or pb.declared is not True:
            return None
        if id(pb) not in dd or pb.result.kind != "played":
            return None
        from tcwsim.retro.sim import save, sim_lines, simulate

        a = simulate(pb, sim_n, seed)
        b = simulate(pb, sim_n, seed + 1)
        for r in (a, b):
            save(r, pb.line.src.deal.pbn_deal(), out / "sim")
        return sim_lines(a, b, imp_event=sc.kind == "IMP")

    def section(pb: PairBoard, title: str, sim: list[str] | None = None) -> list[str]:
        return board_section(pb, dd.get(id(pb)), fam.get(id(pb)), title, sim, sc)

    for c in picks:
        lines += section(c.pb, f"題卡｜{c.category}", sim_of(c.pb))
    for pb in extras:
        lines += section(pb, "補記", sim_of(pb))
    if sample is not None:
        lines += section(sample, f"普通牌抽樣（種子 {seed}）")
    lines += ["## 附錄：全部牌", "",
              (f"| 牌 | 角色 | 本桌 | 另一室 | 團隊（{sc.unit or '原始分差'}） | 對場 | 同約範圍 "
              "| 同約桌數 | 同約基準 | 差額 | 首攻敏感 | 局面家族 |"),
              "| --- | --- | --- | --- | ---: | ---: | --- | ---: | ---: | ---: | --- | --- |"]
    for pb in pbs:
        x = pb.line
        same = same_contract(pb)
        other = "C" if pb.room == "O" else "O"
        f = fam.get(id(pb))
        complete = id(pb) in dd
        natural = x.status == "normal" and x.team_raw is not None
        team = (sc.fmt(sc.value(x.team_raw)) if sc.unit else f"{x.team_raw:+d}") if natural \
            else "—"
        lead = ("是" if lead_sensitive(pb) else "") if complete else "缺牌圖"
        lines.append(
            f"| {x.round}-{x.board} | {ROLE[pb.declared]} | {_first(pb.result.text)} | "
            f"{_first(x.room_result(other).text)} | {team} | "
            f"{_dash(pb.field_imp)} | {same.scope} | {same.tables or '—'} | "
            f"{_fmt(same.baseline)} | {_fmt(same.diff)} | {lead} | "
            f"{'、'.join(f.labels) if f else '缺牌圖'} |")
    with_base = sum(1 for pb in pbs if same_contract(pb).tables)
    lines += ["", f"同約基準覆蓋：{with_base}／{len(pbs)} 副有場上同約桌。", ""]
    out.mkdir(parents=True, exist_ok=True)
    p = out / "教練解答本.md"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p
