"""Entry actions (first call) of the eleven defences against 1NT compared in phase 1.

Each defence is an ordered list of rules; the first rule whose predicate holds is the
call (so priority = list order).  Every defence ends with Pass.

Fairness: all defences share the SAME strength thresholds (taken from TCW v1.1 §16.2.2),
so that differences come from how calls are allocated to hand types, not from how
aggressive each method is.  Definitions follow Larsson (2021) pp. 105-110 and TCW v1.1
§16.2; where the book is silent, the choice is documented in ``notes``.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from tcwsim.hand.evaluate import Hand

MAJORS = ("S", "H")
MINORS = ("D", "C")


@dataclass(frozen=True)
class Context:
    vulnerable: bool = False  # our side
    balancing: bool = False  # (1NT)-P-(P)-?
    weak_nt: bool = False  # opponents' 1NT is 12-14

    @property
    def shift(self) -> int:
        return -2 if self.balancing else 0


# --- shared strength thresholds (TCW v1.1 §16.2.2) ----------------------------

def min_hcp(kind: str, ctx: Context) -> int:
    base = {
        "two54": (9, 11),  # two-suiter, 5-4
        "two55": (7, 9),  # two-suiter, 5-5 or better
        "one6": (7, 9),  # six-card (or longer) one-suiter
        "one5": (10, 12),  # five-card one-suiter (natural methods only)
        "pen": (15, 15),  # penalty double: 15+, balanced or semi-balanced
    }[kind]
    return base[1 if ctx.vulnerable else 0] + (ctx.shift if kind != "pen" else 0)


def two_honours(h: Hand, suit: str) -> bool:
    """TCW「兩大牌」: two of A K Q J (v1.1 例 39 counts ♥KJ94; §3.6 contrasts it
    with「三大牌中有兩張」).  Signed off 2026-11-29."""
    return h.honours(suit, "AKQJ") >= 2


def good_suit(h: Hand, suit: str) -> bool:
    """TCW「長套好」: two of A K Q (stricter reading).  Signed off 2026-11-29."""
    return h.honours(suit, "AKQ") >= 2


def two_suited(h: Hand, a: str, b: str, ctx: Context) -> bool:
    """At least 5-4 in suits a and b (either longer), strong enough for the shape."""
    la, lb = h.length(a), h.length(b)
    if min(la, lb) < 4 or max(la, lb) < 5:
        return False
    kind = "two55" if min(la, lb) >= 5 else "two54"
    return h.hcp >= min_hcp(kind, ctx)


def one_suited(h: Hand, suit: str, ctx: Context, min_len: int = 6) -> bool:
    """``suit`` has ``min_len``+ cards, no other suit has 4+, and the hand is strong
    enough (six-card threshold if the suit has 6+, five-card threshold otherwise)."""
    if h.length(suit) < min_len:
        return False
    if any(h.length(s) >= 4 for s in "SHDC" if s != suit):
        return False
    kind = "one6" if h.length(suit) >= 6 else "one5"
    return h.hcp >= min_hcp(kind, ctx)


def penalty_double(h: Hand, ctx: Context) -> bool:
    return (h.is_balanced or h.is_semi_balanced) and h.hcp >= min_hcp("pen", ctx)


Pred = Callable[[Hand, Context], bool]


@dataclass(frozen=True)
class Rule:
    call: str
    meaning: str
    pred: Pred


@dataclass
class Defence:
    code: str
    name: str
    source: str
    rules: list[Rule]
    notes: list[str] = field(default_factory=list)

    def choose(self, h: Hand, ctx: Context) -> str:
        for rule in self.rules:
            if rule.pred(h, ctx):
                return rule.call
        return "P"

    def matching(self, h: Hand, ctx: Context) -> list[str]:
        """All non-pass calls whose predicate holds (for overlap analysis)."""
        return [r.call for r in self.rules if r.call != "P" and r.pred(h, ctx)]


# --- small predicate builders --------------------------------------------------

def any2(pairs: list[tuple[str, str]]) -> Pred:
    return lambda h, c: any(two_suited(h, a, b, c) for a, b in pairs)


def single(suits: str, min_len: int = 6) -> Pred:
    return lambda h, c: any(one_suited(h, s, c, min_len) for s in suits)


def natural_suit(suit: str) -> Pred:
    """Natural overcall: suit is the longest (ties -> higher), 5+ cards, and either
    one-suited or the longer/higher of a two-suiter that this method has no bid for."""
    def p(h: Hand, c: Context) -> bool:
        if h.suits_by_length()[0] != suit or h.length(suit) < 5:
            return False
        kind = "one6" if h.length(suit) >= 6 else "one5"
        if any(h.length(s) >= 4 for s in "SHDC" if s != suit):
            kind = "two55" if sorted(h.lengths)[-2] >= 5 else "two54"
        return h.hcp >= min_hcp(kind, c)
    return p


PEN = Rule("X", "罰倍：15+，平均或半平均", penalty_double)
MINORS_55 = Rule("2N", "雙低花 5-5 以上", lambda h, c: two_suited(h, "D", "C", c)
                 and min(h.length("D"), h.length("C")) >= 5)
PASS = Rule("P", "其餘", lambda h, c: True)


# --- the eleven defences ----------------------------------------------------------

NAT = Defence("NAT", "自然", "GBB p.105", [
    PEN,
    MINORS_55,
    Rule("2S", "自然 5+♠", natural_suit("S")),
    Rule("2H", "自然 5+♥", natural_suit("H")),
    Rule("2D", "自然 5+♦", natural_suit("D")),
    Rule("2C", "自然 5+♣", natural_suit("C")),
    PASS,
], ["雙套牌叫較長的一門（等長叫較高）。"])

AST = Defence("AST", "Astro", "GBB p.105", [
    PEN,
    MINORS_55,
    Rule("2C", "♥ + 低花", any2([("H", "D"), ("H", "C")])),
    Rule("2D", "♠ + 另一門", any2([("S", "H"), ("S", "D"), ("S", "C")])),
    Rule("2H", "5+♥", single("H", 5)),
    Rule("2S", "5+♠", single("S", 5)),
    Rule("3C", "單套 ♣", single("C")),
    Rule("3D", "單套 ♦", single("D")),
    PASS,
], ["♠♥ 雙套優先 2♦（♠ 為錨），以免與 2♣ 重疊。"])

BRZ = Defence("BRZ", "Brozel", "GBB p.106", [
    MINORS_55,
    Rule("2H", "雙高", any2([("S", "H")])),
    Rule("2C", "♣ + ♥", any2([("C", "H")])),
    Rule("2D", "♦ + ♥", any2([("D", "H")])),
    Rule("2S", "♠ + 低花", any2([("S", "D"), ("S", "C")])),
    Rule("X", "單套（6+）", single("SHDC")),
    PASS,
], ["X = 單套，沒有罰倍。"])

CAP = Defence("CAP", "Cappelletti", "GBB p.106", [
    PEN,
    MINORS_55,
    Rule("2D", "雙高", any2([("S", "H")])),
    Rule("2H", "♥ + 低花", any2([("H", "D"), ("H", "C")])),
    Rule("2S", "♠ + 低花", any2([("S", "D"), ("S", "C")])),
    Rule("3C", "單套 ♣", single("C")),
    Rule("2C", "單套（♦／♥／♠）", single("DHS")),
    PASS,
], ["依 GBB 的實作，單套 ♣ 直接叫 3♣。"])

DONT = Defence("DONT", "DONT", "GBB p.107", [
    MINORS_55,
    Rule("2H", "雙高", any2([("S", "H")])),
    Rule("2S", "♠ + 低花（♠ 較長或等長）", lambda h, c: any(
        two_suited(h, "S", m, c) and h.length("S") >= h.length(m) for m in MINORS)),
    Rule("2D", "♦ + 高花", any2([("D", "H"), ("D", "S")])),
    Rule("2C", "♣ + 較高一門", any2([("C", "D"), ("C", "H"), ("C", "S")])),
    Rule("X", "單套（6+）", single("SHDC")),
    PASS,
], [("GBB 的建設性版要求直接位置 10+；此處改用共用門檻以求公平（GBB 第 108 頁："
     "建設性與破壞性兩版結果無明顯差異）。")])

LDY = Defence("LDY", "Landy", "GBB p.108", [
    PEN,
    MINORS_55,
    Rule("2C", "雙高", any2([("S", "H")])),
    Rule("3C", "單套 ♣", single("C")),
    Rule("2S", "自然 5+♠", natural_suit("S")),
    Rule("2H", "自然 5+♥", natural_suit("H")),
    Rule("2D", "自然 5+♦", natural_suit("D")),
    PASS,
])

MLD = Defence("MLD", "Multi-Landy", "GBB p.109", [
    PEN,
    MINORS_55,
    Rule("2C", "雙高（4-4 以上，5-4 門檻）", lambda h, c: h.length("S") >= 4
         and h.length("H") >= 4 and h.hcp >= min_hcp("two54", c)),
    Rule("2D", "弱單高花（6+，至 11 點）", lambda h, c: any(
        one_suited(h, m, c) and h.hcp <= 11 for m in MAJORS)),
    Rule("2S", "5+♠（建設性）", natural_suit("S")),
    Rule("2H", "5+♥（建設性）", natural_suit("H")),
    Rule("3C", "單套 ♣", single("C")),
    Rule("3D", "單套 ♦", single("D")),
    PASS,
], ["2♦ 的「弱」定為 11 點以下；12 點以上的六張高花走 2♥／2♠。"])

RIP = Defence("RIP", "Ripcord", "GBB p.109", [
    MINORS_55,
    Rule("2S", "4♠ + 6 張低花", lambda h, c: h.length("S") == 4 and any(
        h.length(m) >= 6 for m in MINORS) and h.hcp >= min_hcp("two54", c)),
    Rule("3C", "6♣ + 4♥", lambda h, c: h.length("C") >= 6 and h.length("H") == 4
         and h.hcp >= min_hcp("two54", c)),
    Rule("3D", "6♦ + 4♥", lambda h, c: h.length("D") >= 6 and h.length("H") == 4
         and h.hcp >= min_hcp("two54", c)),
    Rule("2C", "5+♦，或雙高", lambda h, c: two_suited(h, "S", "H", c)
         or natural_suit("D")(h, c)),
    Rule("2H", "轉 ♠（5+）", natural_suit("S")),
    Rule("2D", "轉 ♥（5+）", natural_suit("H")),
    Rule("X", "5+♣", natural_suit("C")),
    PASS,
], ["雙套牌先轉換到較長的一門（等長轉較高），下一輪再叫另一門。"])

SUC = Defence("SUC", "Suction", "GBB p.110", [
    PEN,
    Rule("2C", "♦，或 ♥+♠", lambda h, c: single("D")(h, c) or any2([("H", "S")])(h, c)),
    Rule("2D", "♥，或 ♠+♣", lambda h, c: single("H")(h, c) or any2([("S", "C")])(h, c)),
    Rule("2H", "♠，或 ♣+♦", lambda h, c: single("S")(h, c) or any2([("C", "D")])(h, c)),
    Rule("2S", "♣，或 ♦+♥", lambda h, c: single("C")(h, c) or any2([("D", "H")])(h, c)),
    Rule("2N", "♣+♥ 或 ♦+♠", any2([("C", "H"), ("D", "S")])),
    PASS,
])


def _tcw_x(h: Hand, c: Context) -> bool:
    """♠ + another suit, at least 5-4, with the TCW §16.2.2 discipline."""
    if two_suited(h, "S", "H", c):
        return True  # 5-4 or 4-5 both fine with hearts
    for m in MINORS:
        if not two_suited(h, "S", m, c):
            continue
        if h.length("S") >= 5:
            if h.length("S") >= 6 and h.length(m) == 4 and good_suit(h, "S"):  # noqa: SIM103
                return False  # good 6♠ + 4 minor: bid 2♠
            return True
        if h.length(m) >= 6 or two_honours(h, "S"):  # ♠4 + minor 5: 6m or 兩大牌
            return True
    return False


def _tcw_heart_minor(minor: str) -> Pred:
    def p(h: Hand, c: Context) -> bool:
        if not two_suited(h, "H", minor, c):
            return False
        other = "C" if minor == "D" else "D"
        if h.length(other) > h.length(minor):
            return False  # the other minor is longer: that bid instead
        if h.length(other) == h.length(minor) and minor == "C":
            return False  # equal minors: 2♦ (arbitrary, documented)
        if h.length("H") == 4 and not two_honours(h, "H"):
            return False
        if h.length("H") >= 6 and h.length(minor) == 4 and good_suit(h, "H"):  # noqa: SIM103
            return False  # good 6♥ + 4 minor: bid 2♥
        return True
    return p


def _tcw_major_single(m: str) -> Pred:
    def p(h: Hand, c: Context) -> bool:
        if h.length(m) < 6 or h.hcp < min_hcp("one6", c):
            return False
        others = [s for s in "SHDC" if s != m and h.length(s) >= 4]
        if not others:
            return True
        # 6M + 4 minor with a good suit is still bid as 2M
        return h.length(m) >= 6 and all(s in MINORS and h.length(s) == 4 for s in others) \
            and good_suit(h, m)
    return p


def _tcw_seven(m: str) -> Pred:
    return lambda h, c: h.length(m) >= 7 and min_hcp("one6", c) <= h.hcp <= 11 and all(
        h.length(s) <= 3 for s in "SHDC" if s != m)


def _tcw_good_minor(m: str) -> Pred:
    return lambda h, c: one_suited(h, m, c) and two_honours(h, m)


def make_tcw(code: str, name: str, source: str) -> Defence:
    return Defence(code, name, source, [
        MINORS_55,
        Rule("X", "♠ + 另一門，5-4 以上", _tcw_x),
        Rule("3H", "7 張 ♥，阻擊", _tcw_seven("H")),
        Rule("3S", "7 張 ♠，阻擊", _tcw_seven("S")),
        Rule("2D", "♦ + ♥，5-4 以上", _tcw_heart_minor("D")),
        Rule("2C", "♣ + ♥，5-4 以上", _tcw_heart_minor("C")),
        Rule("2H", "6 張 ♥", _tcw_major_single("H")),
        Rule("2S", "6 張 ♠", _tcw_major_single("S")),
        Rule("3D", "好的 6+♦", _tcw_good_minor("D")),
        Rule("3C", "好的 6+♣", _tcw_good_minor("C")),
        PASS,
    ], [
        "15+ 平均牌 Pass（§16.2.1）。",
        "「兩大牌」暫定為 A K Q J 中兩張（依 v1.1 例 39 的 ♥KJ94）；「長套好」暫定為 A K Q 中兩張。【已簽核 2026-11-29】",
        "低花 4-4 的 ♥ 雙套：叫 2♦（原文未定，暫定）。【已簽核 2026-11-29】",
        "7 張高花：11 點以下叫 3M；12 點以上叫 2M（原文只寫「7 張，阻擊」）。【已簽核 2026-11-29】",
        "進場叫品與 TCW-A 相同；TCW-B 的差異在後續（回覆 A15），第一叫無差別。",
    ])


TCW_A = make_tcw("TCW-A", "台中王制 v1.1", "v1.1 §16.2")
TCW_B = make_tcw("TCW-B", "台中王制 v1.1 + A15", "v1.1 §16.2 + 回覆 A15")

ALL: list[Defence] = [NAT, AST, BRZ, CAP, DONT, LDY, MLD, RIP, SUC, TCW_A, TCW_B]


# --- experimental variants (not signed off; used only to answer v1.1 §21 questions) ---

def _variant(base: Defence, code: str, name: str, replace: dict[str, Rule],
             prepend: list[Rule] | None = None, drop: set[str] | None = None,
             notes: list[str] | None = None) -> Defence:
    rules = [replace.get(r.call, r) for r in base.rules if r.call not in (drop or set())]
    return Defence(code, name, base.source + "（實驗變體）", (prepend or []) + rules,
                   notes or [])


def _seven_good_minor(m: str) -> Pred:
    return lambda h, c: h.length(m) >= 7 and one_suited(h, m, c) and two_honours(h, m)


TCW_C = _variant(TCW_A, "TCW-C", "台中王制：直接 3♣／3♦ 要 7 張", {
    "3D": Rule("3D", "好的 7+♦", _seven_good_minor("D")),
    "3C": Rule("3C", "好的 7+♣", _seven_good_minor("C")),
}, notes=["v1.1 §21 #36 的備選：「7 張純阻擊」。"])


def _tcw_spades(h: Hand, c: Context) -> bool:
    return _tcw_x(h, c) or _tcw_major_single("S")(h, c)


TCW_S1 = _variant(TCW_A, "TCW-S1", "台中王制：X 罰倍，♠ 雙套與 6♠ 改叫 2♠", {
    "2S": Rule("2S", "♠ 6 張，或 ♠ + 另一門 5-4 以上", _tcw_spades),
}, prepend=[PEN], drop={"X"},
    notes=["v1.1 §21 #31 的備選：「X 保留罰倍，♠ 雙套改叫 2♠」。"])

TCW_CS1 = _variant(TCW_S1, "TCW-CS1", "台中王制：TCW-C 加 TCW-S1", {
    "3D": Rule("3D", "好的 7+♦", _seven_good_minor("D")),
    "3C": Rule("3C", "好的 7+♣", _seven_good_minor("C")),
}, notes=["#36 與 #31 的備選合併。"])

VARIANTS: list[Defence] = [TCW_C, TCW_S1, TCW_CS1]
BY_CODE = {d.code: d for d in ALL + VARIANTS}

# --- adopted system (decided 2026-11-29 after the phase-1 simulation) -------------------
# TCW v1.2: #36 (3♣/3♦ need 7 cards) for both; #31 plan 甲: against a weak notrump X is
# for penalty and spade hands bid 2♠. The method depends on the opponents' notrump.
RESOLVED: dict[str, tuple[str, str]] = {"TCW-12": ("TCW-C", "TCW-CS1")}  # (strong, weak)


def resolve(code: str, weak_nt: bool) -> str:
    """The concrete method actually used for ``code`` against this notrump."""
    return RESOLVED[code][1 if weak_nt else 0] if code in RESOLVED else code
