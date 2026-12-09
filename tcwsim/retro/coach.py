"""P2 coach modules: checkable facts and conditional calculations (plan §4.1-4.4, §4.6).

Nothing here grades a decision. Each function states what it compares against.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from tcwsim.dd.score import contract_score, imps
from tcwsim.io.xls_hands import SUITS, vulnerability_of
from tcwsim.retro.contract import PLAYED, Result
from tcwsim.retro.event import PairBoard
from tcwsim.retro.scoring import IMP, Scoring

HCP = {"A": 4, "K": 3, "Q": 2, "J": 1}
GAME_LEVEL = {"N": 3, "S": 4, "H": 4, "D": 5, "C": 5}
RANK = "CDHSN"  # bidding order of strains
NEXT = {"N": "E", "E": "S", "S": "W", "W": "N"}


def side_vul(board: int, side: str) -> bool:
    v = vulnerability_of(board)
    return v == "All" or v == side


def own_sign(pb: PairBoard) -> int:
    return 1 if pb.direction == "NS" else -1


# --- §4.2 two comparisons -------------------------------------------------------

@dataclass
class Alternative:
    """Our room's result replaced by ``text`` (same declarer unless the text says
    otherwise), the other room fixed."""

    text: str
    own_score: int  # from our side
    direct_imp: int  # IMP of (alternative - actual) in our room only
    team_value: float | None  # team score of the board, other room fixed, event unit
    team_change: float | None  # team_value - the actual team score


def alternative(pb: PairBoard, text: str, scoring: Scoring = IMP) -> Alternative:
    """The team columns follow the event's scoring (IMP, board points; None when the
    scoring is unknown); the direct column is always IMP of the two contracts."""
    from tcwsim.retro.contract import parse_result

    x = pb.line
    board = x.board
    alt = parse_result(text).ns_score(board)
    actual = x.room_ns(pb.room)
    other_room = "C" if pb.room == "O" else "O"
    other = x.room_ns(other_room)
    if alt is None or actual is None or other is None:
        raise ValueError(f"{x.round}-{board}：無法比較（調整分或缺桌）")
    s = own_sign(pb)
    # the team's raw swing: own NS pair's room minus own EW pair's room (NS scores)
    team_raw = alt - other if pb.direction == "NS" else other - alt
    new, old = scoring.value(team_raw), scoring.value(x.team_raw)
    change = None if new is None or old is None else new - old
    return Alternative(text, s * alt, imps(s * (alt - actual)), new, change)


def level_alternatives(pb: PairBoard) -> list[str]:
    """Same declarer, strain, doubling and tricks; one level down, one up, game and
    small slam (when different from the actual level)."""
    r = pb.result
    if r.kind != PLAYED:
        return []
    levels = {r.level - 1, r.level + 1, GAME_LEVEL[r.strain], 6} - {r.level}
    out = []
    for lv in sorted(v for v in levels if 1 <= v <= 7):
        res = r.tricks - 6
        tail = str(res) if res >= lv else str(res - lv)
        out.append(f"{lv}{r.strain}{'X' * r.doubled}{r.declarer}{tail}")
    return out


# --- §4.3 same contract -----------------------------------------------------------

@dataclass
class SameContract:
    scope: str  # 同莊位 / 同莊方 / 無場上基準
    tables: int
    spread: dict[str, int]  # result text -> tables
    baseline: float | None  # mean IMP vs Mean of the comparable tables, our side
    diff: float | None  # our IMP vs Mean minus the baseline


def same_contract(pb: PairBoard) -> SameContract:
    """Comparable tables: same board, declarer seat (or side), strain, level and
    doubling, our table left out. Each table's score is turned into IMPs against the
    official Mean from our side; tricks are never averaged."""
    r, x = pb.result, pb.line
    if r.kind != PLAYED or x.mean_ns is None or pb.field_imp is None:
        return SameContract("無場上基準", 0, {}, None, None)
    s = own_sign(pb)

    def key(q: Result, side: bool) -> tuple:
        who = q.side if side else q.declarer
        return (who, q.strain, q.level, q.doubled)

    for scope, side in (("同莊位", False), ("同莊方", True)):
        rows: list[tuple[Result, int, int]] = []
        skip_own = True
        for q, ns, n in x.freq_ns:
            if q.kind != PLAYED or ns is None or key(q, side) != key(r, side):
                continue
            if skip_own and q.text.split()[0] == r.text.split()[0]:
                n -= 1  # leave our own table out once
                skip_own = False
            if n > 0:
                rows.append((q, ns, n))
        total = sum(n for _, _, n in rows)
        if total:
            got = sum(imps(s * (ns - x.mean_ns)) * n for _, ns, n in rows) / total
            spread = {q.text.split()[0]: n for q, _, n in rows}
            return SameContract(scope, total, spread, got, pb.field_imp - got)
    return SameContract("無場上基準", 0, {}, None, None)


# --- §4.4 opening leads -----------------------------------------------------------

def lead_table(pb: PairBoard) -> list[tuple[str, int]] | None:
    """Every opening lead of the defender on lead with declarer's double-dummy tricks
    after it; None when the contract was not played."""
    from endplay.dds import solve_board
    from endplay.types import Deal, Denom, Player

    r = pb.result
    if r.kind != PLAYED:
        return None
    denom = {"S": Denom.spades, "H": Denom.hearts, "D": Denom.diamonds, "C": Denom.clubs,
             "N": Denom.nt}[r.strain]
    deal = Deal(pb.line.src.deal.pbn_deal())
    deal.trump = denom
    deal.first = {"N": Player.north, "E": Player.east, "S": Player.south,
                  "W": Player.west}[NEXT[r.declarer]]
    sym = {Denom.spades: "♠", Denom.hearts: "♥", Denom.diamonds: "♦", Denom.clubs: "♣"}
    order = {Denom.spades: 0, Denom.hearts: 1, Denom.diamonds: 2, Denom.clubs: 3}
    found = sorted(solve_board(deal), key=lambda ct: (order[ct[0].suit], -ct[0].rank.value))
    return [(sym[card.suit] + str(card.rank.abbr), 13 - t) for card, t in found]


def lead_summary(pb: PairBoard) -> str:
    table = lead_table(pb)
    if not table:
        return ""
    need = pb.result.level + 6
    beat = [c for c, t in table if t < need]
    worst = min(t for _, t in table)
    best = max(t for _, t in table)
    head = f"首攻者 {NEXT[pb.result.declarer]}；莊家雙明手墩數 {worst}–{best}（需 {need}）"
    if not beat:
        return head + "；沒有任何首攻能打倒"
    if len(beat) == len(table):
        return head + "；任何首攻都能打倒"
    return head + f"；能打倒的首攻：{' '.join(beat)}"


# --- §4.6 situation families ---------------------------------------------------------

def hcp(hand: dict[str, str]) -> int:
    return sum(HCP.get(c, 0) for s in SUITS for c in hand[s])


@dataclass
class Families:
    labels: list[str]
    cards: str  # 牌張特徵
    potential: str  # 雙明手潛力
    notes: list[str] = field(default_factory=list)

    @property
    def main(self) -> str:
        return self.labels[0]


def _best(dd: dict[str, dict[str, int]], seats: tuple[str, str], strain: str) -> tuple[int, str]:
    return max((dd[s][strain], s) for s in seats)


def families(pb: PairBoard, dd: dict[str, dict[str, int]]) -> Families:
    """Plan §4.6 defaults, from the four hands and the computed double-dummy table."""
    hands = pb.line.src.deal.hands
    board = pb.line.board
    ours = ("N", "S") if pb.direction == "NS" else ("E", "W")
    theirs = ("E", "W") if pb.direction == "NS" else ("N", "S")
    opp_side = "EW" if pb.direction == "NS" else "NS"
    our_hcp = sum(hcp(hands[s]) for s in ours)
    their_hcp = 40 - our_hcp
    fit = {s: sum(len(hands[x][s]) for x in ours) for s in SUITS}
    longest = max(fit.values())
    our_dd = {st: _best(dd, ours, st) for st in RANK}
    their_dd = {st: _best(dd, theirs, st) for st in RANK}
    vul_us, vul_them = side_vul(board, pb.direction), side_vul(board, opp_side)
    labels: list[str] = []
    notes: list[str] = []

    def makes_game(tricks: int, st: str) -> bool:
        return tricks >= GAME_LEVEL[st] + 6

    if any(t >= 13 for t, _ in our_dd.values()):
        labels.append("大滿貫區")
    if any(t >= 12 for t, _ in our_dd.values()) or our_hcp >= 31:
        labels.append("小滿貫區")
    # sacrifice
    games = [(contract_score(GAME_LEVEL[st], st, 0, vul_them, t), st, seat)
             for st, (t, seat) in their_dd.items() if makes_game(t, st)]
    if games:
        g_score, g_st, g_seat = max(games)
        g_level = GAME_LEVEL[g_st]
        for s in SUITS:
            if fit[s] < 9:
                continue
            level = g_level if RANK.index(s) > RANK.index(g_st) else g_level + 1
            if level > 7:
                continue
            t, seat = our_dd[s]
            cost = -contract_score(level, s, 1, vul_us, t) if t < level + 6 else 0
            if cost < g_score:
                labels.append("對方成局、我方可犧牲")
                notes.append(f"犧牲：搶越 {g_level}{g_st}（{g_seat} 家，對方得 {g_score}）；"
                             f"最低 {level}{s}，{seat} 家主打雙明手 {t} 墩，被賭倍失 {cost}")
                break
    game_fits = [s for s in SUITS if fit[s] >= 9 and makes_game(our_dd[s][0], s)]
    if 23 <= our_hcp <= 26 or (our_hcp <= 22 and game_fits):
        labels.append("成局邊界")
    if 27 <= our_hcp <= 30 and not {"大滿貫區", "小滿貫區"} & set(labels):
        labels.append("明確成局")
    cands = [st for st in RANK if (st == "N" or fit.get(st, 0) >= 8)
             and makes_game(our_dd[st][0], st)]
    if len(cands) >= 2:
        scores = {st: contract_score(GAME_LEVEL[st], st, 0, vul_us, our_dd[st][0])
                  for st in cands}
        tricks = sorted((our_dd[st][0] for st in cands), reverse=True)
        if len(set(scores.values())) > 1 or tricks[0] - tricks[1] >= 1:
            labels.append("選將")
    if 17 <= our_hcp <= 23 and 17 <= their_hcp <= 23:
        labels.append("部分合約競叫")
    if longest <= 7 and our_hcp >= 20:
        labels.append("失配")
    if any(len(hands[x][s]) >= 6 and hcp(hands[x]) <= 10 for x in theirs for s in SUITS):
        labels.append("具阻擊條件")
    if not labels:
        labels.append("一般")
    order = ["大滿貫區", "小滿貫區", "對方成局、我方可犧牲", "成局邊界", "明確成局", "選將",
             "部分合約競叫", "失配", "具阻擊條件", "一般"]
    labels.sort(key=order.index)
    sym = {"S": "♠", "H": "♥", "D": "♦", "C": "♣", "N": "NT"}
    cards = (f"我方 {our_hcp} 點；配合 " + " ".join(f"{sym[s]}{fit[s]}" for s in SUITS))
    pot = "我方雙明手最多：" + " ".join(f"{sym[st]}{our_dd[st][0]}" for st in "SHDCN")
    return Families(labels, cards, pot, notes)


def lead_sensitive(pb: PairBoard) -> bool:
    """Some opening leads beat the contract double-dummy and some do not."""
    table = lead_table(pb) if pb.declared is False else None
    if not table:
        return False
    need = pb.result.level + 6
    return len({t < need for _, t in table}) == 2
