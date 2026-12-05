"""Scoring for paired experiments (PRD §9.1, plan R1-1).

The rule, written down because the wrong order also passes A/A and label-swap tests:

    d_v = IMP(candidate NS score - baseline NS score)        for each vulnerability v
    board value = mean of d_v over the four vulnerabilities  (only when all four exist)

Converting each table to IMPs first and subtracting afterwards is wrong:
IMP(620) - IMP(170) = 12 - 5 = 7, while IMP(450) = 10.

Double-dummy tables may be partial (the 2026-12-04 5332 studies solved only the
declarer/strain pairs they needed). A missing cell is never read as zero tricks.
"""

from __future__ import annotations

from collections.abc import Mapping

from tcwsim.dd.score import contract_score, imps
from tcwsim.report import records as R

DDTable = Mapping[str, Mapping[str, int]]  # dd[declarer][strain] -> tricks


class MissingDD(KeyError):
    """The double-dummy result for this declarer/strain was not stored."""


def vulnerable(seat: str, vul: str) -> bool:
    if vul not in R.VULS:
        raise ValueError(f"unknown vulnerability {vul!r}")
    side = "NS" if seat in "NS" else "EW"
    return vul == "both" or vul == side


def tricks_for(dd: DDTable, declarer: str, strain: str) -> int:
    try:
        return int(dd[declarer][strain])
    except KeyError:
        raise MissingDD(f"{declarer}{strain}") from None


def ns_score(level: int | None, strain: str = "", doubled: int = 0, declarer: str = "",
             dd: DDTable | None = None, vul: str = "none") -> int:
    """Score from North-South's point of view. ``level=None`` means passed out (0)."""
    if level is None:
        return 0
    if dd is None:
        raise ValueError("double-dummy table required")
    t = tricks_for(dd, declarer, strain)
    s = contract_score(level, strain, doubled, vulnerable(declarer, vul), t)
    return s if declarer in "NS" else -s


def score_contract(contract, dd: DDTable, vul: str) -> int:
    """Same as ``ns_score`` for a ``tcwsim.bidding.auction.Contract`` (or None)."""
    if contract is None:
        return 0
    return ns_score(contract.level, contract.strain, contract.doubled, contract.declarer, dd, vul)


def cell_d(cand_ns: int, base_ns: int) -> int:
    """IMPs for one vulnerability: positive means the candidate did better."""
    return imps(cand_ns - base_ns)


def pair_cell(base: R.TableRun, cand: R.TableRun) -> R.PairCell:
    if base.vul != cand.vul:
        raise ValueError("pairing tables from different vulnerabilities")
    cell = R.PairCell(vul=base.vul, base_key=base.key, cand_key=cand.key,
                      base_state=base.state, cand_state=cand.state,
                      first_diff=first_difference(base.calls, cand.calls))
    if base.scorable and cand.scorable:
        cell.d = cell_d(cand.ns_score, base.ns_score)  # type: ignore[arg-type]
    else:
        bad = [t for t in (base, cand) if not t.scorable]
        cell.reason = ";".join(f"{t.arm}:{t.reason or t.state}" for t in bad)
    return cell


def first_difference(a: list[str], b: list[str]) -> int | None:
    """Index of the first differing call; None when the auctions are identical."""
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y:
            return i
    return None if len(a) == len(b) else min(len(a), len(b))


def pair_board(base: list[R.TableRun], cand: list[R.TableRun], tags: dict | None = None
               ) -> R.PairBoard:
    """Pair two arms of one board, one table per vulnerability on each side."""
    bv = {t.vul: t for t in base}
    cv = {t.vul: t for t in cand}
    if set(bv) != set(cv):
        raise ValueError("arms have different vulnerabilities")
    first = base[0]
    if any(t.fingerprint != first.fingerprint for t in base + cand):
        raise ValueError("pairing tables from different deals")
    cells = [pair_cell(bv[v], cv[v]) for v in R.VULS if v in bv]
    return R.PairBoard(fingerprint=first.fingerprint, board_id=first.board_id,
                       cand=cand[0].arm, base=first.arm, layer=first.layer,
                       style=first.style, cells=cells, tags=dict(tags or {}))
