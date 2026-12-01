"""Duplicate bridge scoring (Laws of Duplicate Bridge 2017, Law 77) and IMP conversion."""

from __future__ import annotations

TRICK_VALUE = {"C": 20, "D": 20, "H": 30, "S": 30}


def contract_score(level: int, strain: str, doubled: int, vulnerable: bool, tricks: int) -> int:
    """Score for the declaring side.

    ``strain`` is one of C/D/H/S/N; ``doubled`` is 0 (undoubled), 1 (X) or 2 (XX);
    ``tricks`` is the number of tricks won by declarer (0-13).
    """
    if not 1 <= level <= 7 or strain not in "CDHSN" or doubled not in (0, 1, 2):
        raise ValueError(f"invalid contract {level}{strain} x{doubled}")
    if not 0 <= tricks <= 13:
        raise ValueError(f"invalid trick count {tricks}")
    needed = level + 6
    if tricks >= needed:
        return _made(level, strain, doubled, vulnerable, tricks - needed)
    return -_penalty(needed - tricks, doubled, vulnerable)


def _made(level: int, strain: str, doubled: int, vul: bool, over: int) -> int:
    mult = (1, 2, 4)[doubled]
    if strain == "N":
        trick_score = (40 + 30 * (level - 1)) * mult
    else:
        trick_score = TRICK_VALUE[strain] * level * mult
    score = trick_score
    score += (500 if vul else 300) if trick_score >= 100 else 50  # game / part-score bonus
    if level == 6:
        score += 750 if vul else 500
    elif level == 7:
        score += 1500 if vul else 1000
    score += (0, 50, 100)[doubled]  # bonus for making a doubled/redoubled contract
    if doubled == 0:
        score += over * (20 if strain in "CD" else 30)
    else:
        score += over * (200 if vul else 100) * (1 if doubled == 1 else 2)
    return score


def _penalty(down: int, doubled: int, vul: bool) -> int:
    if doubled == 0:
        return down * (100 if vul else 50)
    if vul:
        p = 200 + 300 * (down - 1)
    else:
        p = 100 + 200 * min(down - 1, 2) + 300 * max(down - 3, 0)
    return p * (1 if doubled == 1 else 2)


IMP_LIMITS = (20, 50, 90, 130, 170, 220, 270, 320, 370, 430, 500, 600, 750, 900, 1100,
               1300, 1500, 1750, 2000, 2250, 2500, 3000, 3500, 4000)


def imps(diff: int) -> int:
    """Convert a point difference to IMPs (WBF scale, 0-24)."""
    n = sum(1 for lim in IMP_LIMITS if abs(diff) >= lim)
    return n if diff >= 0 else -n
