"""P3 two-hand simulation (plan §4.5): finds questions, never grades a decision.

Our two hands are fixed; the opponents' 26 cards are dealt at random with no
condition (no auction is used). Every candidate is played by the actual declarer,
double dummy. The output says only "given these two hands, this declarer and this
dealing rule, the contracts score so": counts, not verdicts.

Dealing rule (kept identical to the first one-off run of 2026-12-08 so that its
numbers reproduce): the 26 remaining cards in suit order S H D C and rank order
A..2, ``random.Random(seed)``, shuffled again for every sample; the first 13 cards go
to the first opponent in N E S W order, the rest to the other.
"""

from __future__ import annotations

import json
import random
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path

from tcwsim.dd.score import contract_score, imps
from tcwsim.dd.solver import dd_tables
from tcwsim.io.xls_hands import RANKS, SUITS, vulnerability_of
from tcwsim.retro.contract import PLAYED
from tcwsim.retro.event import PairBoard

SIM_VERSION = "retro.sim 2"  # 2: doubling is part of a candidate
GAME_LEVEL = {"N": 3, "S": 4, "H": 4, "D": 5, "C": 5}
ASK_GAIN = 2.0  # mean IMP gain over the actual contract that makes a board worth asking


ACTUAL, UNDOUBLED = "實際合約", "假設不被賭倍"


@dataclass
class ContractRun:
    contract: str  # e.g. 5D, 4HX
    made: int
    n: int
    mean_imp: float  # mean IMP of this contract minus the actual one, our room only
    note: str = ""  # 實際合約 / 假設不被賭倍 (the actual one was doubled) / ""


@dataclass
class SimResult:
    round: int
    board: int
    declarer: str
    actual: str
    seed: int
    n: int
    version: str
    rule: str
    tricks: dict[str, dict[int, int]] = field(default_factory=dict)  # strain -> tricks -> count
    runs: list[ContractRun] = field(default_factory=list)

    @property
    def ask(self) -> list[ContractRun]:
        """Candidates scoring at least ``ASK_GAIN`` IMPs more than the actual contract
        on average: worth asking about, nothing more."""
        return [r for r in self.runs if r.mean_imp >= ASK_GAIN and r.note != ACTUAL]


def _hand_cards(hand: dict[str, str]) -> set[str]:
    return {s + c for s in SUITS for c in hand[s]}


def deals(pb: PairBoard, n: int, seed: int) -> list[str]:
    hands = pb.line.src.deal.hands
    ours = ("N", "S") if pb.direction == "NS" else ("E", "W")
    theirs = ("E", "W") if pb.direction == "NS" else ("N", "S")
    used = _hand_cards(hands[ours[0]]) | _hand_cards(hands[ours[1]])
    rest = [s + r for s in SUITS for r in RANKS if s + r not in used]
    if len(rest) != 26:
        raise ValueError(f"{pb.line.round}-{pb.line.board}：我方不是 26 張")
    rng = random.Random(seed)

    def pbn(cards: list[str] | set[str]) -> str:
        return ".".join("".join(r for r in RANKS if su + r in cards) for su in SUITS)

    fixed = {s: ".".join(hands[s][su] for su in SUITS) for s in ours}
    out = []
    for _ in range(n):
        rng.shuffle(rest)
        dealt = {theirs[0]: pbn(set(rest[:13])), theirs[1]: pbn(set(rest[13:]))}
        dealt.update(fixed)
        out.append("N:" + " ".join(dealt[s] for s in "NESW"))
    return out


def candidates(pb: PairBoard) -> list[tuple[int, str, int]]:
    """(level, strain, doubled): the actual contract with its doubling, then undoubled:
    one level either way, and the game and small slam in every strain with an 8-card
    fit of ours, and in no trump. When the actual contract was doubled, its undoubled
    twin is listed too (as if the opponents had not doubled)."""
    r = pb.result
    hands = pb.line.src.deal.hands
    ours = ("N", "S") if pb.direction == "NS" else ("E", "W")
    fit = {s: sum(len(hands[x][s]) for x in ours) for s in SUITS}
    out = {(r.level, r.strain), (r.level - 1, r.strain), (r.level + 1, r.strain)}
    for st in [s for s in SUITS if fit[s] >= 8] + ["N"]:
        out |= {(GAME_LEVEL[st], st), (6, st)}
    plain = sorted((lv, st, 0) for lv, st in out if 1 <= lv <= 7)
    actual = (r.level, r.strain, r.doubled)
    return [actual] + [c for c in plain if c != actual]


def simulate(pb: PairBoard, n: int = 400, seed: int = 20261208) -> SimResult:
    r = pb.result
    if r.kind != PLAYED or pb.declared is not True:
        raise ValueError("只模擬我方做莊、有打的牌")
    board = pb.line.board
    vul = vulnerability_of(board)
    our_vul = vul == "All" or vul == pb.direction
    tables = dd_tables(deals(pb, n, seed))
    cands = candidates(pb)
    res = SimResult(pb.line.round, board, r.declarer, r.contract, seed, n, SIM_VERSION,
                    "我方兩手固定；對方 26 張無條件隨機；全部由實際莊家主打；雙明手")
    for st in sorted({st for _, st, _ in cands}):
        res.tricks[st] = dict(sorted(Counter(t[r.declarer][st] for t in tables).items()))
    actual = [contract_score(r.level, r.strain, r.doubled, our_vul, t[r.declarer][r.strain])
              for t in tables]
    for lv, st, dbl in cands:
        scores = [contract_score(lv, st, dbl, our_vul, t[r.declarer][st]) for t in tables]
        diffs = [imps(a - b) for a, b in zip(scores, actual)]
        if (lv, st, dbl) == cands[0] and any(diffs):
            raise RuntimeError("實際合約對自己的差額不是 0")  # baseline check
        note = ACTUAL if (lv, st, dbl) == cands[0] else (UNDOUBLED if r.doubled else "")
        made = sum(t[r.declarer][st] >= lv + 6 for t in tables)
        res.runs.append(ContractRun(f"{lv}{st}{'X' * dbl}", made, n,
                                    round(sum(diffs) / n, 2), note))
    return res


def save(res: SimResult, deal: str, out: Path) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    p = out / f"R{res.round}B{res.board}-seed{res.seed}.json"
    data = asdict(res) | {"deal": deal}
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return p


def order(res: SimResult) -> list[str]:
    """Candidates ranked by mean IMP (used to check stability across seeds)."""
    return [r.contract for r in sorted(res.runs, key=lambda r: (-r.mean_imp, r.contract))]


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% interval of a success share (Wilson); a sample with no failure is not proof
    of certainty."""
    if n == 0:
        return 0.0, 1.0
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5)
    return (c - h) / d, (c + h) / d


SYM = {"S": "♠", "H": "♥", "D": "♦", "C": "♣", "N": "NT"}


def pretty(contract: str) -> str:
    """5D -> 5♦, 4HX -> 4♥X."""
    body = contract.rstrip("X")
    return body[:-1] + SYM[body[-1]] + contract[len(body):]


def sim_lines(a: SimResult, b: SimResult | None = None, imp_event: bool = True) -> list[str]:
    sym = SYM
    lines = [f"**兩手模擬**【模型，只找題】：{a.rule}；{a.n} 次，種子 {a.seed}，{a.version}。", ""]
    if not imp_event:
        lines += ["本場團隊賽不是 IMP 計分；下表仍只看本室 IMP，僅供找題。", ""]
    lines += ["| 合約 | 說明 | 成功次數 | 95% 區間 | 平均比實際合約（只看本室 IMP） |",
              "| --- | --- | ---: | --- | ---: |"]
    for r in a.runs:
        lo, hi = wilson(r.made, r.n)
        lines.append(f"| {pretty(r.contract)} | {r.note} | {r.made}/{r.n} | "
                     f"{lo:.0%}–{hi:.0%} | {r.mean_imp:+.1f} |")
    tr = "；".join(f"{sym[st]} " + "、".join(f"{t} 墩 {c} 次" for t, c in d.items())
                  for st, d in a.tricks.items())
    lines += ["", f"莊家墩數分布：{tr}。"]
    if b is not None:
        same = order(a) == order(b)
        lines.append(f"換種子 {b.seed} 重跑：排序{'不變' if same else '有變'}"
                     f"（{' > '.join(pretty(c) for c in order(b))}）。")
    ask = a.ask
    lines += ["", ("登記：" + "、".join(pretty(r.contract) for r in ask)
                   + f" 平均比實際多 {ASK_GAIN:g} IMP 以上，值得追問；"
                   "待兩人分開補出關鍵叫品、可選行動與賽日約定，再評品質。") if ask
              else "登記：沒有候選平均多 2 IMP 以上。", ""]
    return lines
