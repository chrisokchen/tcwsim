"""Sample auctions for human review (M6 verification ③), one Markdown file per defence.

Format follows Bridge/memory.md: who opens and vulnerability before the table;
columns 次序 | 北 | 東 | 南 | 西, one round per row, the closing third pass shown as '=';
North's hand above South's.
"""

from __future__ import annotations

import sys
from pathlib import Path

from tcwsim.bidding.engine import Board, bid_board
from tcwsim.dd.score import contract_score
from tcwsim.dd.solver import dd_tables
from tcwsim.deal.dealer import Dealer, balanced, hcp_between
from tcwsim.hand.evaluate import Hand, deal_hands
from tcwsim.systems.defenses import ALL

# dealer East: boards 2, 6, 10, 14 cover the four vulnerabilities
BOARDS = [(2, True, False, "南北有身價"), (6, False, True, "東西有身價"),
          (10, True, True, "雙有身價"), (14, False, False, "雙無身價")]
SYM = dict(zip("SHDC", "♠♥♦♣"))


def fmt(h: Hand) -> str:
    return "  ".join(f"{SYM[s]}{' '.join(h.suits[s]) or '—'}" for s in "SHDC") + f"  （{h.hcp}）"


def render(code: str, n_strong: int, n_weak: int, seed: int) -> str:
    out = [f"# 抽樣拍賣｜{code}", "",
           ("> 由 `tcwsim.report.samples` 產生。只收南北有進場的牌。請標記「明顯不合理」的叫品，"
            "並註明是定義問題還是引擎問題。"), ""]
    k = 0
    for weak, n in ((False, n_strong), (True, n_weak)):
        lo, hi = (12, 14) if weak else (15, 17)
        dealer = Dealer(seed=seed + weak)
        picked: list[tuple[str, object, tuple]] = []
        for pbn in dealer.deal(n * 12, lambda b, lo=lo, hi=hi: hcp_between(b, "E", lo, hi) & balanced(b, "E")):
            board = BOARDS[len(picked) % 4]
            st = bid_board(Board(deal_hands(pbn), code, weak_nt=weak, ns_vul=board[1],
                                 ew_vul=board[2]))
            if st.entry is not None:
                picked.append((pbn, st, board))
            if len(picked) == n:
                break
        tables = dd_tables([p[0] for p in picked])
        for (pbn, st, board), dd in zip(picked, tables):
            k += 1
            hands = st.board.hands
            c = st.auction.contract()
            if c is None:
                result = "全員 Pass"
            else:
                tricks = dd[c.declarer][c.strain]
                vul = board[1] if c.declarer in "NS" else board[2]
                score = contract_score(c.level, c.strain, c.doubled, vul, tricks)
                ns = score if c.declarer in "NS" else -score
                result = f"{c}，雙明手 {tricks} 墩，南北 {ns:+d}"
            out += [(f"## {k}｜第 {board[0]} 板｜東家開叫 {'12–14' if weak else '15–17'} 1NT，"
                     f"{board[3]}"), "", "```",
                    f"        北 {fmt(hands['N'])}",
                    f"西 {fmt(hands['W'])}",
                    f"                                  東 {fmt(hands['E'])}",
                    f"        南 {fmt(hands['S'])}", "```", ""]
            out += st.auction.table()
            out += ["", f"**結果**：{result}", "", "**叫牌依據**：", ""]
            for s in st.steps[1:]:
                tag = "腳本" if s.by == "script" else "自然"
                out.append(f"- {s.seat} {s.call}：{s.reason}（{tag}）")
            out += ["", "審查：□ 合理　□ 不合理 → 說明：＿＿", ""]
    return "\n".join(out)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "defs/auctions")
    target.mkdir(parents=True, exist_ok=True)
    for d in ALL:
        (target / f"{d.code}.md").write_text(render(d.code, 20, 10, seed=1130), encoding="utf-8")
    print("written", target)
