"""How a team event scores a board (plan reply B1): IMP, board-a-match, or unknown.

The team sheets print one number per board in the ``IMP`` cell whatever the event
scores; a board-a-match event prints its own display there (e.g. +5 / -5 for a win or
a loss and +2 or -2 for a tie, where both teams get 2). Win, tie or loss is therefore
taken from the raw difference of the two tables, never from the printed sign. The
board points of a board-a-match event are accepted only when they add up to every
round's printed VP; otherwise the event is "unknown" and only raw results are shown.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from tcwsim.dd.score import imps

IMP_KIND, BAM_KIND, UNKNOWN = "IMP", "BAM", "未知"
WIN, TIE, LOSS = "贏", "平", "輸"


def _sign(v: float) -> int:
    return (v > 0) - (v < 0)


@dataclass(frozen=True)
class Scoring:
    kind: str
    win: float = 0.0  # board-a-match points of a won board (a lost board scores 0)
    tie: float = 0.0  # ... of a tied board, to each team
    evidence: str = ""

    @property
    def label(self) -> str:
        if self.kind == IMP_KIND:
            return "IMP"
        if self.kind == BAM_KIND:
            return f"每牌一比（贏 {self.win:g}、平 {self.tie:g}、輸 0）"
        return "未知（只列原始分差，不換算）"

    @property
    def unit(self) -> str:
        return {IMP_KIND: "IMP", BAM_KIND: "板分"}.get(self.kind, "")

    def sign(self, raw: int | None) -> int | None:
        """+1 the team gained the board, 0 flat or tied, -1 lost it."""
        if raw is None:
            return None
        return _sign(imps(raw)) if self.kind == IMP_KIND else _sign(raw)

    def outcome(self, raw: int | None) -> str | None:
        s = self.sign(raw)
        return None if s is None else {1: WIN, 0: TIE, -1: LOSS}[s]

    def value(self, raw: int | None) -> float | None:
        """The team's score of the board in this event's unit (None: unknown)."""
        if raw is None:
            return None
        if self.kind == IMP_KIND:
            return imps(raw)
        if self.kind == BAM_KIND:
            return {1: self.win, 0: self.tie, -1: 0.0}[_sign(raw)]
        return None

    def fmt(self, v: float | None, signed: bool = True) -> str:
        if v is None:
            return "—"
        return f"{v:+g}" if signed and self.kind == IMP_KIND else f"{v:g}"

    def team_text(self, raw: int | None) -> str:
        if raw is None:
            return "團隊：無（調整或缺桌）"
        if self.kind == IMP_KIND:
            return f"團隊 {imps(raw):+d} IMP"
        if self.kind == BAM_KIND:
            return f"團隊這副{self.outcome(raw)}（{self.value(raw):g} 板分）"
        return f"團隊原始分差 {raw:+d}"

    def check(self, raw: int | None, printed: int | None) -> str | None:
        """The printed cell against the raw difference; None when it agrees."""
        if raw is None or printed is None or self.kind == UNKNOWN:
            return None
        if self.kind == IMP_KIND:
            want: tuple[float, ...] = (imps(raw),)
        elif raw > 0:
            want = (self.win,)
        elif raw < 0:
            want = (-self.win,)
        else:
            want = (self.tie, -self.tie)  # a tie is printed + on one sheet, - on the other
        if printed in want:
            return None
        return f"團隊分 表上 {printed}，依 {self.label} 應為 {'或'.join(f'{w:g}' for w in want)}"


IMP = Scoring(IMP_KIND, evidence="預設")


def detect(sheets, ledgers) -> Scoring:
    """``sheets``: the event's team sheets; ``ledgers``: sheet name -> board ledgers."""
    boards = [x for v in ledgers.values() for x in v
              if x.status == "normal" and x.team_raw is not None and x.team_imp is not None]
    if not boards:
        return Scoring(UNKNOWN, evidence="沒有可比對的牌")
    share = sum(imps(x.team_raw) == x.team_imp for x in boards) / len(boards)
    if share >= 0.99:
        return Scoring(IMP_KIND, evidence=f"{share:.1%} 的牌等於 IMP 換算")
    wins = Counter(abs(x.team_imp) for x in boards if x.team_raw != 0)
    ties = Counter(abs(x.team_imp) for x in boards if x.team_raw == 0)
    if not wins:
        return Scoring(UNKNOWN, evidence=f"IMP 吻合 {share:.0%}，沒有勝負牌可推板分")
    bam = Scoring(BAM_KIND, float(wins.most_common(1)[0][0]),
                  float(ties.most_common(1)[0][0]) if ties else 0.0)
    checked = matched = 0
    for sh in sheets:
        for rnd, h in sh.rounds.items():
            if h.own_ns.is_bye or h.vp[0] is None:
                continue
            bl = [x for x in ledgers[sh.sheet] if x.round == rnd]
            if not bl or any(x.status != "normal" or x.team_raw is None for x in bl):
                continue
            checked += 1
            matched += abs(sum(bam.value(x.team_raw) for x in bl) - h.vp[0]) < 0.01
    if checked and matched == checked:
        return Scoring(BAM_KIND, bam.win, bam.tie,
                       f"IMP 吻合 {share:.0%}；板分加總等於 VP：{checked}／{checked} 圈")
    return Scoring(UNKNOWN, evidence=(f"IMP 吻合 {share:.0%}；板分（贏 {bam.win:g}、平 "
                                      f"{bam.tie:g}、輸 0）只對上 {matched}／{checked} 圈 VP"))
