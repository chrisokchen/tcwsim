"""Contract result strings of the scoring workbooks.

Forms seen in every team workbook so far (2025-2026 events):

* ``4SW-1``  level, strain (S/H/D/C/N), X/XX, declarer, ``-n`` = down n
* ``3NXS3``  the number after the declarer is the level reached (3 = made exactly,
  4 = one overtrick), so tricks = 6 + that number
* ``P``      passed out
* ``A``      adjusted score (director); the sheet shows Dif 0 / IMP 0, which is not
  a natural flat board
* blank      no result (bye or missing table)
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from tcwsim.dd.score import contract_score
from tcwsim.io.xls_hands import vulnerability_of

_PLAY = re.compile(r"^([1-7])([SHDCN])(X{0,2})([NESW])(-\d+|\d)$")

PLAYED, PASSED, ADJUSTED, MISSING = "played", "passed", "adjusted", "missing"


@dataclass(frozen=True)
class Result:
    kind: str  # PLAYED / PASSED / ADJUSTED / MISSING
    text: str
    level: int = 0
    strain: str = ""  # S H D C N
    doubled: int = 0
    declarer: str = ""  # N E S W
    tricks: int = 0

    @property
    def side(self) -> str:
        if not self.declarer:
            return ""
        return "NS" if self.declarer in ("N", "S") else "EW"

    @property
    def contract(self) -> str:
        """``4S`` / ``3NX`` style, without declarer and result."""
        if self.kind != PLAYED:
            return self.kind
        return f"{self.level}{self.strain}{'X' * self.doubled}"

    @property
    def over(self) -> int:
        """Tricks above (positive) or below (negative) the contract."""
        return self.tricks - (self.level + 6) if self.kind == PLAYED else 0

    def ns_score(self, board: int) -> int | None:
        """Score from North-South's side; None for adjusted / missing results."""
        if self.kind == PASSED:
            return 0
        if self.kind != PLAYED:
            return None
        vul = vulnerability_of(board)
        side_vul = vul == "All" or vul == self.side
        s = contract_score(self.level, self.strain, self.doubled, side_vul, self.tricks)
        return s if self.side == "NS" else -s


class ResultError(ValueError):
    pass


def parse_result(text: object) -> Result:
    """Parse the first token of a result cell (``"4SW-1 50"`` -> 4♠ by W down 1)."""
    raw = "" if text is None else str(text).strip()
    tok = raw.split()[0] if raw else ""
    if tok == "":
        return Result(MISSING, raw)
    if tok == "P":
        return Result(PASSED, raw)
    if tok == "A":
        return Result(ADJUSTED, raw)
    m = _PLAY.match(tok)
    if not m:
        raise ResultError(f"看不懂的合約字串 {raw!r}")
    level, strain, x, decl, res = m.groups()
    level = int(level)
    n = int(res)
    tricks = 6 + level + n if n < 0 else 6 + n
    if n >= 0 and n < level:
        raise ResultError(f"成約數 {n} 小於階數 {level}：{raw!r}")
    return Result(PLAYED, raw, level, strain, len(x), decl, tricks)
