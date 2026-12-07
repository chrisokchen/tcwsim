"""Markdown report of a system audit (plain Traditional Chinese, conclusion first)."""

from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Self

from tcwsim.audit.core import (
    GAP_CODES,
    SANITY_CODES,
    Board,
    Call,
    Summary,
    analyse,
    analyse_seed,
    hand_str,
    static_scan,
)
from tcwsim.audit.gold import GoldResult

SYM = {"S": "♠", "H": "♥", "D": "♦", "C": "♣"}
GAP_NAME = {"forcing_stop": "停在迫叫叫品", "gf_below_game": "GF 停在局下",
            "insufficient": "樹裡的叫品低於前一叫", "fallback": "欠一叫但定義檔沒有叫品（共用收尾補叫）"}
SANITY_NAME = {"too_low": "牌力夠卻叫太低（26 點以上沒進局，或 33 點以上沒滿貫）",
               "too_high": "21 點以下叫到成局，又沒有九張配合",
               "short_trump": "王牌不到七張",
               "nt_with_fit": "有九張以上高花配合卻打無王",
               "not_longest": "王牌比最長的配合少兩張以上"}
RANK_NAME = {"priority": "定義檔的順序", "specificity": "bbDsl 依條件寬窄自動排",
             "selection_rules": "開叫規則"}


def sym(bid: str) -> str:
    if bid in ("Pass", "P"):
        return "P"
    if bid.endswith("NT"):
        return bid
    return bid[:-1] + SYM.get(bid[-1], bid[-1])


def seq(path: tuple[str, ...] | list[str]) -> str:
    return "–".join(sym(b) for b in path) or "（開叫）"


def _cell(s: str, n: int = 60) -> str:
    s = s.replace("|", "／").replace("\n", " ")
    return s if len(s) <= n else s[: n - 1] + "…"


def _gap_rows(s: Summary, code: str, top: int) -> list[str]:
    boards = s.flags.get(code, [])
    by: dict[str, list[Board]] = defaultdict(list)
    for b in boards:
        by[b.key].append(b)
    if code == "fallback":
        return _fallback_rows(boards, top)
    rows = []
    for key, bs in sorted(by.items(), key=lambda kv: -len(kv[1]))[:top]:
        b = bs[0]
        last = [c for c in b.calls if c.bid != "Pass"][-1]
        who = "S" if last.seat == "N" else "N"
        rows.append(f"| {seq(b.ns_bids)} | {len(bs)} | {b.seed} | {who} | {hand_str(b.hands[who])} "
                    f"| {_cell(last.node.desc if last.node else '', 40)} |")
    return rows


def _fallback_rows(boards: list[Board], top: int) -> list[str]:
    """Where the general engine's fallback first bid: the auction up to there and the
    hand that had no call in the definition."""
    by: dict[str, list[tuple[Board, Any, Any]]] = defaultdict(list)
    for b in boards:
        i = next(k for k, c in enumerate(b.calls) if c.ranked_by == "fallback" and c.bid != "Pass")
        prev = [c for c in b.calls[:i] if c.bid != "Pass"]
        by[seq([c.bid for c in prev])].append((b, b.calls[i], prev[-1] if prev else None))
    rows = []
    for key, xs in sorted(by.items(), key=lambda kv: -len(kv[1]))[:top]:
        b, c, last = xs[0]
        rows.append(f"| {key} | {len(xs)} | {b.seed} | {c.seat} | {hand_str(b.hands[c.seat])} "
                    f"| {_cell(last.node.desc if last is not None and last.node else '', 40)} |")
    return rows


def pair_key(p: Any) -> tuple[str, str, str]:
    return seq(p.path), sym(p.winner.bid), sym(p.loser.bid)


class ReviewEntry(str):
    """The reason text of an accepted overlap, with the fingerprint of the two rules
    (conditions and priorities) and the definition version it was accepted under."""

    fp: str = ""
    version: str = ""

    def __new__(cls, reason: str, fp: str = "", version: str = "") -> Self:
        e = super().__new__(cls, reason)
        e.fp, e.version = fp, version
        return e


def pair_fp(p: Any) -> str:
    """Fingerprint of an overlap: both rules' conditions and priorities (AUD-03)."""
    raw = f"{p.winner.path}|{p.winner.cond}|{p.loser.path}|{p.loser.cond}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:10]


def load_reviewed(path: str | Path | None) -> dict[tuple[str, str, str], ReviewEntry]:
    """Overlaps the partnership has looked at and accepted.

    One per line, as printed in the report:
      叫序 ; 先試 ; 後試 ; 說明 [; 指紋 [; 定義版本]]
    e.g. 1♣–1♥ ; 2♥ ; 1NT ; §4.3 有支持先加叫 ; 3f9a0c1d22 ; 9253bfcec995
    With a fingerprint, the acceptance holds only while both rules are unchanged; a
    line without one (older format) is accepted whatever the rules say.
    """
    out: dict[tuple[str, str, str], ReviewEntry] = {}
    if not path:
        return out
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        f = [x.strip() for x in line.split(" ; ")]
        f += [""] * (6 - len(f))
        out[(f[0], f[1], f[2])] = ReviewEntry(f[3], f[4], f[5])
    return out


def accepted(p: Any, reviewed: dict) -> bool:
    e = reviewed.get(pair_key(p))
    if e is None:
        return False
    fp = getattr(e, "fp", "")
    return not fp or fp == pair_fp(p)


def render(s: Summary, doc: Any, gold: list[GoldResult] | None = None, top: int = 25,
           reviewed: dict[tuple[str, str, str], str] | None = None) -> str:
    st = static_scan(doc)
    reviewed = reviewed or {}
    gaps = sum(len(s.flags.get(c, [])) for c in GAP_CODES)
    sanity = sum(len(s.flags.get(c, [])) for c in SANITY_CODES)
    shadowed = [x for x in s.shadowed()
                if not any(k[0] == seq(x[0].path[:-1]) and k[2] == sym(x[0].bid) for k in reviewed)]
    every = sorted(s.pairs.values(), key=lambda p: -p.count)
    fallback = [p for p in every if p.loser.catch_all]
    seen = [p for p in every if not p.loser.catch_all and accepted(p, reviewed)]
    pairs = [p for p in every if not p.loser.catch_all and not accepted(p, reviewed)]
    stale = {pair_key(p) for p in pairs if pair_key(p) in reviewed}
    old_format = sum(1 for e in reviewed.values() if not getattr(e, "fp", ""))
    default_share = s.default_boards / s.opened if s.opened else 0
    labelled = any(k != "未標" for k in st["status"])
    unchecked_calls = sum(sum(c.values()) for c in s.unchecked_use.values())
    L: list[str] = []
    w = L.append
    w(f"# 制度健檢報告：{Path(s.doc_path).name}")
    w("")
    if s.engine == "general":
        w(f"> 隨機 {s.n:,} 副，發牌者與身價隨種子輪替，東西全程 Pass（tcwsim 通用引擎叫牌，套用座位、"
          "已 Pass、身價覆寫，tcwsim 逐叫檢查）。")
        w("> 每一題都附種子；重演：`tcwsim audit <定義檔> --engine general --show <種子>`。")
    else:
        w(f"> 隨機 {s.n:,} 副，北家發牌，東西全程 Pass（bbDsl 引擎叫牌，tcwsim 逐叫檢查）。")
        w("> 每一題都附種子；重演：`tcwsim audit <定義檔> --show <種子>`。")
    w("")
    w("## 0. 摘要")
    w("")
    w("| 類別 | 數量 | 說明 |")
    w("| --- | --- | --- |")
    w(f"| 1. 缺口 | {gaps} 副 | 停在迫叫叫品、GF 停在局下、叫品低於前一叫"
      + ("、欠一叫但定義檔沒有叫品" if s.engine == "general" else "") + " |")
    dead = st["dead_invites"]
    w(f"| 1b. 邀請沒有續叫 | {len(dead)} 個叫品 | 牌義是邀請，底下沒有任何叫品，同伴永遠無法接受（看 1.1） |")
    w(f"| 2. 衝突或被遮蔽 | {len(shadowed)} 個叫品幾乎叫不到；{len(pairs)} 組重疊待看 | 同一手牌同時符合兩個叫品，前面的先被選（已審 {len(seen)} 組不列） |")
    if labelled:
        w(f"| 3. 工作預設 | {default_share:.1%} 的牌經過【預】 | 條文沒寫、轉寫時補的收尾 |")
    else:
        w("| 3. 工作預設 | 未標記 | 定義檔沒有 `notes.status` 標記，分不出條文與轉寫者補的，所以不顯示比例 |")
    over = (f"{st['overrides']} 組情境覆寫：座位、已 Pass、身價已套用，{len(s.flags.get('cannot_run', []))} 副遇到無法判斷的"
            if s.engine == "general" else f"另有 {st['overrides']} 組情境覆寫（座位、身價、競叫）不執行")
    w(f"| 4. 程式做不到 | {sum(st['unchecked'].values())} 個叫品有不執行的條件，實際用到 {unchecked_calls} 次 | {over} |")
    w(f"| 合理性（請看） | {sanity} 個旗標 | 最後合約看起來不對，可能屬於上面任何一類 |")
    if gold is not None:
        ok = sum(g.tag != "XX" for g in gold)
        w(f"| 標準答案 | {ok}／{len(gold)} 相同 | 搭檔親自填的叫序 |")
    w("")
    w(f"開叫 {s.opened:,} 副（{s.opened / s.n:.0%}）；開叫以後南北共 {s.calls:,} 個叫品。"
      f"叫牌樹 {st['nodes']:,} 個叫品，這次用到 {len(s.used):,} 個（{len(s.used) / st['nodes']:.0%}）。")
    w("")
    gap_boards = len({b.seed for c in GAP_CODES for b in s.flags.get(c, [])})
    bids = s.calls + s.opened
    w("三種比例分開看（AUD-07）：")
    w("")
    w("| 節點被走到 | 規則確實執行 | 叫牌完整、可計分 |")
    w("| ---: | ---: | ---: |")
    w(f"| {len(s.used) / st['nodes']:.1%}（{len(s.used):,}／{st['nodes']:,} 個叫品） "
      f"| {(bids - unchecked_calls) / bids:.1%}（{bids - unchecked_calls:,}／{bids:,} 個叫品沒有不執行的條件） "
      f"| {(s.opened - gap_boards) / s.opened:.1%}（{s.opened - gap_boards:,}／{s.opened:,} 副沒有缺口） |"
      if bids and s.opened else "| — | — | — |")
    w("")
    if stale:
        w(f"> 已審檔裡有 {len(stale)} 組的規則（條件或優先順序）改過了，重新列在 2.2，標「已審但規則已改」。")
        w("")
    if old_format:
        w(f"> 已審檔有 {old_format} 行沒有指紋（舊格式），規則改了也不會重新列出；建議從 2.2 複製新格式。")
        w("")

    # 1 gaps
    w("## 1. 缺口：這手牌下一聲叫什麼？")
    w("")
    w("下表每一行是一種叫序。「輪到」那一家的牌在右邊，叫序停在這裡不合規則，請寫出他該叫什麼。")
    w("")
    for code in GAP_CODES:
        rows = _gap_rows(s, code, top)
        w(f"### {GAP_NAME[code]}（{len(s.flags.get(code, []))} 副）")
        w("")
        if not rows:
            w("沒有。")
            w("")
            continue
        w("| 叫序 | 副數 | 種子 | 輪到 | 那家的牌（點力） | 最後一叫的意思 |")
        w("| --- | --- | --- | --- | --- | --- |")
        L.extend(rows)
        w("")
    w(f"### 1.1 邀請之後沒有任何續叫（{len(dead)} 個叫品）")
    w("")
    w("結構檢查，不靠抽樣：牌義標為邀請（`forcing: invitational`），底下卻沒有叫品。")
    w("同伴不論多強都只能 Pass，叫序一律停在這裡。請寫出接受（和拒絕以外的其他選擇）怎麼叫。")
    w("")
    if dead:
        w("| 叫序 | 這次走到 | status | 意思 |")
        w("| --- | ---: | --- | --- |")
        for info in sorted(dead, key=lambda i: (-s.used.get(i.path, 0), i.path))[:top]:
            w(f"| {seq(info.path)} | {s.used.get(info.path, 0)} | {info.status} | {_cell(info.desc, 50)} |")
        if len(dead) > top:
            w(f"| …另 {len(dead) - top} 個 | | | |")
    else:
        w("沒有。")
    w("")

    # 2 conflicts
    w("## 2. 衝突或被遮蔽")
    w("")
    w("「先試」和「後試」兩個叫品，同一手牌都符合，引擎選了先試的那個。")
    w("排序方式是「bbDsl 依條件寬窄自動排」時，順序是程式決定的，不是制度，最需要你看。")
    w("「預」或沒有手牌條件的兜底叫品（例如「其他牌都叫 2♠」），本來就是撿剩下的牌，不列；完整清單在同名的 .tsv。")
    w(f"已審過、確認順序沒問題的 {len(seen)} 組也不列（`--reviewed` 檔）。兜底叫品的重疊另有 {len(fallback)} 組，只在 .tsv。")
    w("")
    w(f"### 2.1 幾乎叫不到的叫品（{len(shadowed)} 個）")
    w("")
    w("符合條件的牌裡，有八成以上被前面的叫品先拿走。依被拿走的副數排序。")
    w("")
    if shadowed:
        w("| 叫序 | 符合 | 實際叫到 | 被誰拿走 | status | 意思 | 種子 |")
        w("| --- | --- | --- | --- | --- | --- | --- |")
        for info, m, ch in shadowed[:top]:
            takers = sorted((p for p in every if p.loser.path == info.path), key=lambda p: -p.count)
            by = "、".join(f"{sym(p.winner.bid)} {p.count}" for p in takers[:3])
            w(f"| {seq(info.path)} | {m} | {ch} | {by} | {info.status} | {_cell(info.desc, 40)} "
              f"| {s.shadow_seed.get(info.path, '')} |")
    else:
        w("沒有。")
    w("")
    w(f"### 2.2 最常重疊的叫品（前 {min(top, len(pairs))} 組，共 {len(pairs)} 組待看）")
    w("")
    w("看過覺得順序對，把那一行的「叫序 ; 先試 ; 後試 ; 理由」加進已審檔，下次就不再列。")
    w("")
    if pairs:
        w("| 叫序 | 先試 | 後試 | 副數 | 後試被拿走的比例 | 排序方式 | status（先／後） | 種子 | 指紋 |")
        w("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
        for p in pairs[:top]:
            ratio = p.count / s.matched[p.loser.path] if s.matched[p.loser.path] else 0
            mark = "（已審但規則已改）" if pair_key(p) in stale else ""
            w(f"| {seq(p.path)}{mark} | {sym(p.winner.bid)} {_cell(p.winner.desc, 30)} "
              f"| {sym(p.loser.bid)} {_cell(p.loser.desc, 30)} | {p.count} | {ratio:.0%} "
              f"| {RANK_NAME[p.ranked_by]} | {p.winner.status}／{p.loser.status} | {p.seed} "
              f"| {pair_fp(p)} |")
    else:
        w("沒有。")
    w("")

    # 3 defaults
    w("## 3. 工作預設")
    w("")
    if not labelled:
        w("這份定義檔沒有 `notes.status`，分不出哪些叫品出自條文、哪些是轉寫時補的。")
        w("建議比照 TCW 定義檔，在每個叫品的 `notes` 加 `status`（原／確／定／補／讀／預）與 `source`（條文節次）。")
        w("")
    else:
        tot = sum(s.status.values())
        w(f"南北叫出的 {tot:,} 個叫品（含開叫），依 status 分：")
        w("")
        w("| status | 次數 | 比例 |")
        w("| --- | --- | --- |")
        grouped: Counter = Counter()
        for k, v in s.status.items():
            grouped["預（含並列）" if "預" in k else k] += v
        for k, v in grouped.most_common():
            w(f"| {k} | {v:,} | {v / tot:.1%} |")
        w("")
        w(f"**最常用到的【預】叫品**（前 {top} 個）。用得越多，越值得請搭檔給答案：")
        w("")
        w("| 叫序 | 次數 | 意思 | 出處 |")
        w("| --- | --- | --- | --- |")
        for p, c in s.default_use.most_common(top):
            i = s.infos[p]
            w(f"| {seq(p)} | {c} | {_cell(i.desc, 40)} | {_cell(i.source, 20)} |")
        w("")
    if s.numeric_use:
        w(f"**轉寫時訂的數字，最常用到的**（前 {min(10, len(s.numeric_use))} 個）：")
        w("")
        w("| 叫序 | 次數 | 意思 |")
        w("| --- | --- | --- |")
        for p, c in s.numeric_use.most_common(10):
            w(f"| {seq(p)} | {c} | {_cell(s.infos[p].desc, 50)} |")
        w("")

    # 4 cannot
    w("## 4. 程式做不到")
    w("")
    w("這一類**搭檔不用改約定**，是 bbDsl 要補的能力。")
    w("")
    w("| 項目 | 數量 | 影響 |")
    w("| --- | --- | --- |")
    for f, c in st["unchecked"].most_common():
        use = sum(s.unchecked_use[f].values())
        w(f"| 手牌條件 `{f}` | {c} 個叫品 | 寫了但不檢查；這次被叫出 {use} 次，條件等於沒寫 |")
    if s.engine == "general":
        cr = s.flags.get("cannot_run", [])
        items = Counter(x.split(":", 1)[1] for b in cr for f in b.flags if f.code == "cannot_run"
                        for x in f.detail.split("；") if ":" in x)
        top_items = "、".join(f"`{k}` {v}" for k, v in items.most_common(5))
        w(f"| 情境覆寫（`context_overrides`） | {st['overrides']} 組 | 座位、已 Pass、身價已套用；"
          f"仍無法判斷或不能執行的有 {len(cr)} 副{('：' + top_items) if top_items else ''} |")
    else:
        w(f"| 情境覆寫（`context_overrides`） | {st['overrides']} 組 | 座位、身價、已 Pass、敵方介入，引擎都不讀 |")
    w(f"| 防守叫牌（`defensive`、`defense_to`） | {st['defensive']}＋{st['defense_to']} 組 | 引擎不執行 |")
    w(f"| 特約（`conventions`） | {st['conventions']} 項 | 只列名稱，滿貫工具等不執行 |")
    if gold is not None:
        star = [g for g in gold if g.tag == "OK*"]
        if star:
            w(f"| 標準答案的後段 | {len(star)} 副 | {'；'.join(g.case + '：' + g.why for g in star)} |")
    w("")

    # sanity
    w("## 5. 合理性（請看）")
    w("")
    w("規則和 tcwsim 第一階段相同（`tcwsim.sanity.checker`）。旗標不一定是錯，可能是制度的取捨。")
    w("")
    for code in SANITY_CODES:
        bs = s.flags.get(code, [])
        w(f"### {SANITY_NAME[code]}（{len(bs)} 副）")
        w("")
        if not bs:
            w("沒有。")
            w("")
            continue
        by: dict[str, list[Board]] = defaultdict(list)
        for b in bs:
            by[b.key].append(b)
        w("| 叫序 | 副數 | 種子 | 說明 |")
        w("| --- | --- | --- | --- |")
        for key, xs in sorted(by.items(), key=lambda kv: -len(kv[1]))[: max(10, top // 2)]:
            d = next(f.detail for f in xs[0].flags if f.code == code)
            w(f"| {seq(xs[0].ns_bids)} | {len(xs)} | {xs[0].seed} | {_cell(d, 40)} |")
        w("")

    # coverage
    unreached = sorted(p for p in st["paths"] if p not in s.used and len(p) <= 2)
    w("## 6. 本次未覆蓋")
    w("")
    w(f"前兩叫之內、這次沒有叫到的叫品 {len(unreached)} 個。沒叫到不代表叫不到，可能只是副數不夠或東西不叫。")
    w("")
    if unreached:
        w("、".join(seq(p) for p in unreached[:80]) + ("……" if len(unreached) > 80 else ""))
        w("")

    if gold is not None:
        w("## 7. 標準答案")
        w("")
        w("| 編號 | 結果 | 標準 | 引擎 | 說明 |")
        w("| --- | --- | --- | --- | --- |")
        for g in gold:
            w(f"| {g.case} | {g.tag} | {seq(g.want)} | {seq(g.got)} | {g.why} |")
        w("")
    return "\n".join(L)


def pairs_tsv(s: Summary) -> str:
    rows = ["叫序\t先試\t後試\t副數\t後試符合\t後試叫到\t排序方式\t先試status\t後試status\t先試出處\t後試出處\t種子"]
    for p in sorted(s.pairs.values(), key=lambda p: -p.count):
        rows.append("\t".join(str(x) for x in (
            seq(p.path), sym(p.winner.bid), sym(p.loser.bid), p.count, s.matched[p.loser.path],
            s.chosen[p.loser.path], RANK_NAME[p.ranked_by], p.winner.status, p.loser.status,
            p.winner.source, p.loser.source, p.seed)))
    return "\n".join(rows) + "\n"


def show(doc: Any, seed: int, dealer: str = "N", engine: str = "bbdsl") -> str:
    """One deal, call by call: what matched and what was chosen."""
    if engine == "general":
        from tcwsim.engine.system import DefinitionBidder
        b = analyse_seed(doc, DefinitionBidder(doc), seed)
        L = [f"種子 {seed}，{b.dealer} 發牌，身價 {b.vul}，東西全程 Pass（通用引擎）"]
    else:
        b = analyse(doc, seed, dealer)
        L = [f"種子 {seed}，{dealer} 發牌，東西全程 Pass"]
    for seat in "NESW":
        L.append(f"  {seat} {hand_str(b.hands[seat])}")
    L.append("叫序：" + seq(b.ns_bids))
    for c in b.calls:
        L.append(_show_call(c))
    for f in b.flags:
        L.append(f"旗標 {f.code}：{f.detail}")
    return "\n".join(L)


def _show_call(c: Call) -> str:
    head = f"{c.seat} {sym(c.bid):4}"
    if c.node:
        head += f" [{c.node.status}] {c.node.desc}  {c.node.source}"
    else:
        head += f" ({c.reasoning})"
    if c.matches and len(c.matches) > 1:
        head += "\n        也符合：" + "、".join(f"{sym(m.bid)}[{m.status}]" for m in c.matches[1:])
    return head
