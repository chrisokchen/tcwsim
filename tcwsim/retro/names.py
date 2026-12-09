"""Player names as entered at the table (plan reply C2).

Names on the score sheets are typed by the players themselves into the scoring app
each round and nobody checks them, so a pair may carry a wrong name. Corrections come
only from a private table that someone has confirmed; nothing is renamed on a guess.
The check below lists rounds where one person seems to sit in two pairs at once.

``name-fixes.tsv`` (private, one header line), tab separated:
event, round, original pair, corrected pair, confirmed by, date, note
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

PAIR_ATTRS = ("own_ns", "own_ew", "opp_ns", "opp_ew")


@dataclass
class NameFix:
    event: str
    round: int
    original: tuple[str, ...]
    corrected: tuple[str, ...]
    confirmed_by: str
    date: str
    note: str = ""


def read_fixes(path: str | Path) -> list[NameFix]:
    out = []
    for i, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines()):
        parts = [p.strip() for p in line.split("\t")]
        if i == 0 or not line.strip():
            continue
        if len(parts) < 6 or not parts[1].isdigit() or not parts[4]:
            raise ValueError(f"{path} 第 {i + 1} 行：要有賽事、圈、原名、更正名、確認人、日期")
        out.append(NameFix(parts[0], int(parts[1]), tuple(parts[2].split()),
                           tuple(parts[3].split()), parts[4], parts[5],
                           parts[6] if len(parts) > 6 else ""))
    return out


def apply_fixes(event: str, sheets, butler, fixes: list[NameFix]) -> tuple[list[str], list[str]]:
    """Rename confirmed pairs in the round headers of ``sheets`` (team and D sheets)
    and, when the wrong pair is left nowhere else, in ButlerP. Returns (what was
    changed, problems)."""
    done: list[str] = []
    problems: list[str] = []
    for fx in (f for f in fixes if f.event == event):
        hits = 0
        for sh in sheets:
            h = sh.rounds.get(fx.round)
            for attr in PAIR_ATTRS if h is not None else ():
                pl = getattr(h, attr)
                if set(pl.names) == set(fx.original):
                    pl.names = fx.corrected
                    hits += 1
        if not hits:
            problems.append(f"名單更正：第 {fx.round} 圈找不到 {' '.join(fx.original)}")
            continue
        left = any(set(getattr(h, a).names) == set(fx.original)
                   for sh in sheets for h in sh.rounds.values() for a in PAIR_ATTRS)
        renamed = 0
        if not left:
            for b in butler:
                if set(b.names) == set(fx.original):
                    b.names = fx.corrected
                    renamed += 1
        done.append(f"第 {fx.round} 圈 {' '.join(fx.original)} → {' '.join(fx.corrected)}"
                    f"（{fx.confirmed_by} {fx.date} 確認；名單 {hits} 處"
                    + (f"、ButlerP {renamed} 列" if renamed else "、ButlerP 未改（原名仍在別圈）")
                    + (f"；{fx.note}" if fx.note else "") + "）")
    return done, problems


def same_round_duplicates(sheets) -> list[str]:
    """A person in two different pairs in the same round: one of them is mistyped."""
    pairs: dict[int, set[frozenset[str]]] = defaultdict(set)
    for sh in sheets:
        for rnd, h in sh.rounds.items():
            for attr in PAIR_ATTRS:
                names = frozenset(n for n in getattr(h, attr).names if n)
                if names:
                    pairs[rnd].add(names)
    out = []
    for rnd in sorted(pairs):
        by_name: dict[str, list[frozenset[str]]] = defaultdict(list)
        for p in pairs[rnd]:
            for n in p:
                by_name[n].append(p)
        for n, ps in sorted(by_name.items()):
            if len(ps) > 1:
                shown = "、".join(sorted(" ".join(sorted(p)) for p in ps))
                out.append(f"名單請確認：第 {rnd} 圈 {n} 同時在 {shown}（可能誤植）")
    return out
