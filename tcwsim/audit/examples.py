"""System-text examples as gold auctions (plan R2-7).

A system text (e.g. TCW v1.3 §19) gives worked examples: a heading
``#### 例 N｜title``, a sentence naming dealer and vulnerability, North and South
hands in a code block, and the auction as a table 次序|北|東|南|西 with P and
``=`` (the final pass). Uncontested examples (East-West pass throughout) are
replayed with the uninterfered engine and compared call by call.

An example may give alternatives for a call, e.g. ``甲：3♥／乙：4♥``: any of
them counts as a match.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from tcwsim.engine.hand import ORDER, SUITS, Hand
from tcwsim.engine.uninterfered import Table, bid_table

SYM = "♠♥♦♣"
VUL_WORDS = {"雙無身價": "none", "南北有身價": "NS", "東西有身價": "EW", "雙有身價": "both"}
DEALER_WORDS = {"北": "N", "東": "E", "南": "S", "西": "W"}


@dataclass
class Example:
    num: str
    title: str
    dealer: str
    vul: str
    north: Hand
    south: Hand
    calls: list[list[str]]        # per call: accepted alternatives ("P" for pass)
    contested: bool


@dataclass
class Result:
    ex: Example
    table: Table
    match: bool
    first_diff: int | None = None  # index of the first different call
    notes: list[str] = field(default_factory=list)


def _hand(line: str) -> Hand:
    line = re.sub(r"[0-9]+ *點", "", line)
    suits = {s: "" for s in SUITS}
    for m in re.finditer(r"([♠♥♦♣])((?:\s*(?:10|[AKQJ2-9]))+)", line):
        cards = re.findall(r"10|[AKQJ2-9]", m[2])
        suits[SUITS[SYM.index(m[1])]] = "".join(c.replace("10", "T") for c in cards)
    return Hand(suits)


def _call(cell: str) -> list[str]:
    cell = cell.strip()
    if cell in ("P", "="):
        return ["P"]
    alts = re.findall(r"[1-7](?:NT|[♠♥♦♣])|XX|X|P|=", cell)
    alts = ["P" if a == "=" else a for a in alts]
    return [a.translate(str.maketrans(SYM, "SHDC")).replace("NT", "N") for a in alts]


def parse(text: str, start: str = "## 19.", end: str = "## 20.") -> list[Example]:
    body = text[text.index(start):text.index(end)] if start in text else text
    out = []
    for blk in re.split(r"(?=^#### 例 )", body, flags=re.MULTILINE)[1:]:
        head = re.match(r"#### 例 (\d+)｜?(.*)", blk)
        intro = blk.split("\n\n", 2)[1] if "\n\n" in blk else ""
        dealer = next((v for k, v in DEALER_WORDS.items() if intro.startswith(k + "家先叫")), "N")
        vul = next((v for k, v in VUL_WORDS.items() if k in intro), "none")
        code = blk.split("```")[1].strip().split("\n")
        rows = [[c.strip() for c in r.strip().strip("|").split("|")]
                for r in re.findall(r"^\| \d+ \|.*$", blk, flags=re.MULTILINE)]
        cells = [c for r in rows for c in r[1:5]]
        # the table starts at North; drop empty cells before the dealer
        seq = [c for c in cells if c != ""]
        opp = [c for i, c in enumerate(cells) if i % 2 == 1 and c not in ("", "P", "=")]
        north = next((x for x in code if x.lstrip().startswith("北")), "")
        south = next((x for x in code if x.lstrip().startswith("南")), "")
        out.append(Example(head[1], head[2].strip(), dealer, vul, _hand(north), _hand(south),
                           [_call(c) for c in seq], bool(opp)))
    return out


def _rest(north: Hand, south: Hand) -> tuple[Hand, Hand]:
    used = {(s, c) for h in (north, south) for s in SUITS for c in h.suits[s]}
    rest = [(s, c) for s in SUITS for c in ORDER if (s, c) not in used]

    def mk(cards):
        return Hand({s: "".join(c for ss, c in cards if ss == s) for s in SUITS})
    return mk(rest[:13]), mk(rest[13:])


def replay(ex: Example, bidder, mode: str = "strict") -> Result:
    east, west = _rest(ex.north, ex.south)
    hands = {"N": ex.north, "E": east, "S": ex.south, "W": west}
    t = bid_table(hands, bidder, ex.dealer, ex.vul, mode=mode)
    got = t.calls
    diff = next((i for i, (g, w) in enumerate(zip(got, ex.calls)) if g not in w), None)
    if diff is None and len(got) != len(ex.calls):
        diff = min(len(got), len(ex.calls))
    return Result(ex, t, diff is None, diff)
