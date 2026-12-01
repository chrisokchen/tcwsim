"""Swing attribution (plan M10): where does method A gain or lose against method B?

Two views (audit 2026-11-29 §6):
- ``by_entry_pair``: per pair of entry calls, every opportunity is counted (deals with
  no swing included), so a group's mean per opportunity and per swing can both be read;
- ``by_divergence``: per first call where the two auctions differ (same public prefix,
  same seat), which locates errors made after an identical entry, e.g. a different
  answer to the same 2NT ask.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

import numpy as np

from tcwsim.match.runner import MethodResult
from tcwsim.stats.paired import imp_array


@dataclass
class Group:
    key: tuple[str, ...]
    chances: int  # deals in the group
    swings: int  # deals with a non-zero IMP result
    total: int  # IMPs for A
    worst: int  # deal index with the largest loss for A
    best: int  # deal index with the largest gain for A

    @property
    def per_chance(self) -> float:
        return self.total / self.chances

    @property
    def per_swing(self) -> float:
        return self.total / self.swings if self.swings else 0.0


def _groups(keys: list[tuple[str, ...] | None], d: np.ndarray) -> list[Group]:
    idx: dict[tuple[str, ...], list[int]] = defaultdict(list)
    for k, key in enumerate(keys):
        if key is not None:
            idx[key].append(k)
    out = []
    for key, ks in idx.items():
        v = d[ks]
        out.append(Group(key, len(ks), int((v != 0).sum()), int(v.sum()),
                         ks[int(np.argmin(v))], ks[int(np.argmax(v))]))
    out.sort(key=lambda g: g.total)
    return out


def _trim(rows: list[Group], top: int) -> list[Group]:
    return rows[:top] + rows[-top:] if len(rows) > 2 * top else rows


def by_entry_pair(a: MethodResult, b: MethodResult, top: int = 12) -> list[Group]:
    d = imp_array(a.ns_score - b.ns_score)
    keys = [(ea or "P", eb or "P") for ea, eb in zip(a.entries, b.entries)]
    return _trim(_groups(keys, d), top)


def first_divergence(x: str, y: str) -> tuple[str, str, str, str] | None:
    """(seat, common prefix, call in A, call in B) of two auctions dealt by East."""
    cx, cy = x.split(), y.split()
    for i in range(max(len(cx), len(cy))):
        ax = cx[i] if i < len(cx) else "-"
        ay = cy[i] if i < len(cy) else "-"
        if ax != ay:
            return "ESWN"[i % 4], " ".join(cx[:i]), ax, ay
    return None


def by_divergence(a: MethodResult, b: MethodResult, top: int = 12) -> list[Group]:
    d = imp_array(a.ns_score - b.ns_score)
    keys = [first_divergence(x, y) for x, y in zip(a.auctions, b.auctions)]
    return _trim(_groups(keys, d), top)
