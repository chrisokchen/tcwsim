"""System health check (plan phase 1): find gaps, conflicts, working defaults and
things the program cannot do, in a bbDsl definition.

How it works: bbDsl bids each random deal (East-West pass, as in bbDsl's own
simulator). After the auction, every North-South call is replayed against the tree:
which node was chosen, which sibling nodes the hand also matched, whether the node
is forcing, and the node's notes (status / source). Hand matching is bbDsl's own
code, so there is one reading of "does this hand fit this bid" (plan §3.3).

The four categories (plan §2.1):
  1 gap        stopped on a forcing call; game force ended below game; illegal call
  2 conflict   a hand matched two or more sibling nodes and the earlier one always or
               mostly wins (shadowing); reported per pair so the partnership can decide
  3 default    calls that came from working defaults (status containing 預) or from
               numbers the transcriber set (notes.numeric)
  4 cannot     hand conditions bbDsl silently skips (suit_quality, ...), seat /
               vulnerability / competition that the simulator does not run
Plus contract sanity (shared rules in tcwsim.sanity.checker.contract_flags), which
points at problems of any category.

Engines (R2-10, PRD AUD-10): ``bbdsl`` (default, as in phase 2) bids with bbDsl's
simulator from one dealer. ``general`` bids with tcwsim's uninterfered engine
(legacy mode): the dealer and the vulnerability rotate from deal to deal, so seats 3
and 4 and passed responders are checked too; overrides for seat, passed hand and
vulnerability are applied, and sibling matching uses the effective (overridden)
nodes. Two more flags: ``fallback`` (the definition had no call where the side owed
one; the shared fallback bid) and ``cannot_run`` (bbDsl reported a condition or an
override it could not run on the way).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

try:
    import bbdsl.core.hand_generator as _hg
    from bbdsl.core import sim_engine as se
    from bbdsl.core.loader import load_document
except ImportError as e:  # pragma: no cover - depends on the environment
    raise ImportError(
        "tcwsim audit needs bbDsl. Install it into this environment, e.g.\n"
        "  uv pip install --python .venv/Scripts/python.exe -e ../bbDsl"
    ) from e

from tcwsim.bidding.auction import Auction, Contract
from tcwsim.sanity.checker import Flag, contract_flags

SUITS = ("spades", "hearts", "diamonds", "clubs")
NS = ("N", "S")
# HandConstraint fields that bbDsl's _matches_constraint does not check: bbDsl's own
# list (since B3, ``conditions`` any_of / all_of are checked and only what their
# branches hold unchecked is listed, as ``conditions.<field>``).
UNCHECKED = se.UNCHECKED_HAND_FIELDS
FORCING_STOP = {"one_round": "F1", "game": "GF", "slam": "SL"}


def _install_pattern_cache() -> None:
    """bbDsl rebuilds the shape catalogue on every match; cache it (speed only)."""
    orig = getattr(_hg, "_shape_patterns_from_catalog", None)
    if orig is None or getattr(orig, "_tcwsim_cached", False):
        return
    cache: dict[int, Any] = {}

    def cached(p: Any) -> Any:
        # not cache.setdefault(id(p), orig(p)): that evaluates orig(p) every time
        # (until 12/06 the cache never saved anything)
        key = id(p)
        if key not in cache:
            cache[key] = orig(p)
        return cache[key]

    cached._tcwsim_cached = True  # type: ignore[attr-defined]
    _hg._shape_patterns_from_catalog = cached


def load(path: str | Path) -> Any:
    _install_pattern_cache()
    return load_document(str(path))


# --------------------------------------------------------------------------- nodes

@dataclass(frozen=True)
class NodeInfo:
    path: tuple[str, ...]          # NS bids up to and including this node
    status: str                    # notes.status, or "未標"
    source: str
    desc: str
    forcing: str | None            # bbDsl ForcingLevel value
    numeric: bool                  # notes.numeric: a number the transcriber set
    unchecked: tuple[str, ...]     # hand fields bbDsl does not check
    catch_all: bool                # no hand condition at all
    preemptive: bool
    cond: str = ""                 # hand condition and priority, canonical (AUD-03)

    @property
    def bid(self) -> str:
        return self.path[-1]

    @property
    def is_default(self) -> bool:
        return "預" in self.status


def _text(x: Any) -> str:
    if x is None:
        return ""
    if isinstance(x, str):
        return x
    if isinstance(x, dict):
        return str(x.get("zh-TW") or x.get("en") or next(iter(x.values()), ""))
    return str(x)


def node_info(node: Any, path: tuple[str, ...]) -> NodeInfo:
    m = getattr(node, "meaning", None)
    notes = getattr(m, "notes", None) if m else None
    nd = notes if isinstance(notes, dict) else {}
    hand = getattr(m, "hand", None) if m else None
    unchecked = se.unchecked_fields(hand)
    forcing = getattr(m, "forcing", None) if m else None
    return NodeInfo(
        path=path,
        status=str(nd.get("status") or "未標"),
        source=str(nd.get("source") or ""),
        desc=_text(getattr(m, "description", None) if m else None),
        forcing=getattr(forcing, "value", forcing),
        numeric=bool(nd.get("numeric")),
        unchecked=unchecked,
        catch_all=hand is None,
        preemptive=bool(getattr(m, "preemptive", False)) if m else False,
        cond=_cond(hand, getattr(node, "priority", None)),
    )


def _cond(hand: Any, priority: Any) -> str:
    import json

    h = hand.model_dump(mode="json", exclude_none=True) if hasattr(hand, "model_dump") else hand
    return json.dumps({"hand": h, "priority": priority}, sort_keys=True, ensure_ascii=False)


def walk(doc: Any) -> Iterator[tuple[tuple[str, ...], Any]]:
    """Every node of the opening tree with its NS path."""
    def rec(nodes: list[Any], path: tuple[str, ...]) -> Iterator[tuple[tuple[str, ...], Any]]:
        for n in nodes or []:
            if not getattr(n, "bid", None):
                continue
            p = path + (n.bid,)
            yield p, n
            yield from rec((n.responses or []) + (n.continuations or []), p)
    yield from rec(doc.openings or [], ())


# --------------------------------------------------------------------------- boards

def bid_rank(bid: str) -> int:
    return se._BID_RANK[bid]


def is_game(bid: str) -> bool:
    return bid == "3NT" or bid_rank(bid) >= bid_rank("4H")


def is_slam(bid: str) -> bool:
    return bid_rank(bid) >= bid_rank("6C")


def hand_str(h: Any) -> str:
    sym = "♠♥♦♣"
    return " ".join(s + ("".join(getattr(h, su)).replace("T", "10") or "—")
                    for s, su in zip(sym, SUITS)) + f"（{h.hcp}）"


@dataclass
class Call:
    seat: str
    path: tuple[str, ...]          # NS bids before this call
    bid: str                       # "Pass" or a bid
    node: NodeInfo | None          # chosen node (None for Pass)
    opening: bool                  # chosen from the opening ladder (selection_rules)
    matches: list[NodeInfo]        # sibling nodes the hand matched, in the engine's order
    ranked_by: str                 # "priority" | "specificity" | "selection_rules"
    reasoning: str


@dataclass
class Board:
    seed: int
    dealer: str
    hands: dict[str, Any]
    calls: list[Call]
    auction: list[tuple[str, str]]  # (seat, bid) incl. East-West
    flags: list[Flag] = field(default_factory=list)
    vul: str = "none"

    @property
    def ns_bids(self) -> list[str]:
        return [c.bid for c in self.calls if c.bid != "Pass"]

    @property
    def key(self) -> str:
        return " ".join(self.ns_bids) or "（四家 Pass）"


def _to_calls(auction: list[tuple[str, str]], dealer: str) -> Auction:
    a = Auction(dealer=dealer)
    for _, b in auction:
        a.calls.append("P" if b == "Pass" else b.replace("NT", "N"))
    return a


def analyse(doc: Any, seed: int, dealer: str = "N") -> Board:
    deal = se.generate_deal(seed=seed)
    return analyse_deal(doc, deal, seed, dealer)


def analyse_deal(doc: Any, deal: Any, seed: int, dealer: str = "N") -> Board:
    res = se.simulate_deal(doc, deal=deal, dealer=dealer)
    hands = {"N": deal.north, "E": deal.east, "S": deal.south, "W": deal.west}
    patterns = doc.definitions.patterns if doc.definitions else None
    calls: list[Call] = []
    path: list[str] = []
    for step in res.auction:
        if step.seat not in NS:
            continue
        current = se._navigate_tree(doc, path) if path else None
        cands = se._get_candidates(current, doc)
        if current is None:
            node = se._find_node_by_bid(cands, step.bid) if step.bid != "Pass" else None
            info = node_info(node, (step.bid,)) if node is not None else None
            calls.append(Call(step.seat, tuple(path), step.bid, info, True, [],
                              "selection_rules", step.reasoning))
        else:
            ranked = se._rank_candidates(cands)
            by = "priority" if any(getattr(n, "priority", None) is not None for n in cands) \
                else "specificity"
            matched = [node_info(n, tuple(path) + (n.bid,)) for n in ranked
                       if getattr(n, "bid", None) and se._matches_constraint(
                           hands[step.seat], getattr(n.meaning, "hand", None) if n.meaning else None,
                           shape_patterns=patterns)]
            # a tree may hold explicit "Pass" nodes; bbDsl treats choosing one as passing
            info = next((x for x in matched if x.bid == step.bid), None)
            calls.append(Call(step.seat, tuple(path), step.bid, info, False, matched, by,
                              step.reasoning))
        if step.bid != "Pass":
            path.append(step.bid)
    board = Board(seed, dealer, hands, calls, [(s.seat, s.bid) for s in res.auction])
    board.flags = board_flags(board, res)
    return board


def board_flags(b: Board, res: Any) -> list[Flag]:
    flags: list[Flag] = []
    if res is not None and any("no sufficient" in s.reasoning for s in res.auction):
        flags.append(Flag("insufficient", "樹裡的叫品低於前一叫"))
    bids = [c for c in b.calls if c.bid != "Pass"]
    if not bids:
        return flags
    gf = False
    for c in bids:
        f = c.node.forcing if c.node else None
        if f in ("game", "slam"):
            gf = True
        elif f == "invitational":
            gf = False          # the definition itself releases the force (e.g. TCW §6.4)
    last = bids[-1]
    final = last.bid
    f = last.node.forcing if last.node else None
    if f == "one_round" or (f == "game" and not is_game(final)) or (f == "slam" and not is_slam(final)):
        flags.append(Flag("forcing_stop", f"{final} 是 {FORCING_STOP[f]}，同伴 Pass"))
    elif gf and not is_game(final):
        flags.append(Flag("gf_below_game", f"已 GF，停在 {final}"))
    a = _to_calls(b.auction, b.dealer)
    c: Contract | None = a.contract()
    if c is not None and c.declarer in NS:
        p = "S" if c.declarer == "N" else "N"
        hcp = b.hands[c.declarer].hcp + b.hands[p].hcp
        fit = {s[0].upper(): len(getattr(b.hands[c.declarer], s)) + len(getattr(b.hands[p], s))
               for s in SUITS}
        flags += contract_flags(c, hcp, fit, contested=False)
    return flags


# --------------------------------------------------------------------------- summary

GAP_CODES = ("forcing_stop", "gf_below_game", "insufficient", "fallback")
CANNOT_CODES = ("cannot_run",)
ENGINES = ("bbdsl", "general")
SANITY_CODES = ("too_low", "too_high", "short_trump", "nt_with_fit", "not_longest")


@dataclass
class Pair:
    path: tuple[str, ...]
    winner: NodeInfo
    loser: NodeInfo
    ranked_by: str
    count: int = 0
    seed: int = 0


@dataclass
class Summary:
    doc_path: str
    n: int = 0
    opened: int = 0
    calls: int = 0                                   # NS bids below the opening
    flags: dict[str, list[Board]] = field(default_factory=lambda: defaultdict(list))
    status: Counter = field(default_factory=Counter)  # chosen node status, NS bids
    default_boards: int = 0
    default_use: Counter = field(default_factory=Counter)   # path -> uses
    numeric_use: Counter = field(default_factory=Counter)
    unchecked_use: dict[str, Counter] = field(default_factory=lambda: defaultdict(Counter))
    infos: dict[tuple[str, ...], NodeInfo] = field(default_factory=dict)
    pairs: dict[tuple, Pair] = field(default_factory=dict)
    matched: Counter = field(default_factory=Counter)   # path -> hands that matched it
    chosen: Counter = field(default_factory=Counter)    # path -> hands that chose it
    shadow_seed: dict[tuple[str, ...], int] = field(default_factory=dict)
    used: Counter = field(default_factory=Counter)      # path -> uses (all NS bids)
    seeds: dict[str, int] = field(default_factory=dict)  # auction key -> first seed
    engine: str = "bbdsl"

    def add(self, b: Board) -> None:
        self.n += 1
        bids = [c for c in b.calls if c.bid != "Pass"]
        if not bids:
            return
        self.opened += 1
        self.seeds.setdefault(b.key, b.seed)
        touched_default = False
        for c in bids:
            if c.node is None:
                continue
            p = c.node.path
            self.infos[p] = c.node
            if not c.opening:
                self.calls += 1
            self.status[c.node.status] += 1
            if c.node.is_default:
                touched_default = True
                self.default_use[p] += 1
            if c.node.numeric:
                self.numeric_use[p] += 1
            for f in c.node.unchecked:
                self.unchecked_use[f][p] += 1
        self.default_boards += touched_default
        for c in b.calls:
            if c.node is not None:
                self.used[c.node.path] += 1     # coverage, explicit Pass nodes included
        for c in b.calls:
            if c.opening or not c.matches:
                continue
            win = c.matches[0]
            for m in c.matches:
                self.matched[m.path] += 1
                self.infos.setdefault(m.path, m)
            self.chosen[win.path] += 1
            for m in c.matches[1:]:
                if m.is_default or (m.status == "未標" and m.catch_all):
                    continue          # an intended fallback, not a rival
                key = (win.path, m.path)
                pr = self.pairs.get(key)
                if pr is None:
                    pr = self.pairs[key] = Pair(c.path, win, m, c.ranked_by, 0, b.seed)
                pr.count += 1
                self.shadow_seed.setdefault(m.path, b.seed)
        for f in b.flags:
            self.flags[f.code].append(b)

    # ---- derived lists

    def shadowed(self, min_matched: int = 3) -> list[tuple[NodeInfo, int, int]]:
        """Nodes that hands matched but that (almost) never won: (info, matched, chosen)."""
        out = []
        losers = {k[1] for k in self.pairs}
        for p in losers:
            m, ch = self.matched[p], self.chosen[p]
            if self.infos[p].catch_all:
                continue          # a node without a hand condition is "whatever is left"
            if m >= min_matched and ch / m <= 0.2:
                out.append((self.infos[p], m, ch))
        out.sort(key=lambda t: (-(t[1] - t[2]), t[2]))   # most hands taken away first
        return out


def _tcw_hands(deal: Any) -> dict[str, Any]:
    from tcwsim.engine.hand import Hand

    def h(bh):
        return Hand({"S": "".join(bh.spades), "H": "".join(bh.hearts),
                     "D": "".join(bh.diamonds), "C": "".join(bh.clubs)})
    return {"N": h(deal.north), "E": h(deal.east), "S": h(deal.south), "W": h(deal.west)}


def rotation(i: int) -> tuple[str, str]:
    """Dealer and vulnerability of deal ``i`` (the seed) in a rotating run."""
    from tcwsim.report.records import VULS
    return "NESW"[i % 4], VULS[(i // 4) % 4]


def analyse_general(doc: Any, bidder: Any, deal: Any, seed: int, dealer: str = "N",
                    vul: str = "none") -> Board:
    """One deal bid by the general uninterfered engine (legacy mode), replayed
    call by call against the effective tree (R2-10)."""
    from bbdsl.core import contexts as C

    from tcwsim.engine import uninterfered as U
    from tcwsim.engine.public import to_bb

    hands = {"N": deal.north, "E": deal.east, "S": deal.south, "W": deal.west}
    t = U.bid_table(_tcw_hands(deal), bidder, dealer, vul, mode="legacy")
    patterns = doc.definitions.patterns if doc.definitions else None
    a = Auction(dealer=dealer)
    calls: list[Call] = []
    path: list[str] = []
    auction: list[tuple[str, str]] = []
    off_tree = False
    for tr in t.trace:
        bb = "Pass" if tr.call == "P" else to_bb(tr.call) if tr.call[0].isdigit() else tr.call
        if tr.seat in NS:
            ctx = U.context(a, "NS", vul)
            if tr.layer == "fallback":
                calls.append(Call(tr.seat, tuple(path), bb, None, not path, [], "fallback",
                                  tr.rule_id))
                off_tree = off_tree or tr.call != "P"
            elif not path:
                n = se._find_node_by_bid(doc.openings or [], bb) if bb != "Pass" else None
                info = node_info(n, (bb,)) if n is not None else None
                calls.append(Call(tr.seat, (), bb, info, True, [], "selection_rules", tr.rule_id))
            elif not off_tree:
                parent = se.navigate(doc, path, ctx)
                cands, _ = C.children(parent, se._get_candidates(parent, doc), ctx, doc.contexts)
                eff = [C.effective_node(n, ctx, doc.contexts)[0] for n in cands]
                ranked = se._rank_candidates(eff)
                by = "priority" if any(getattr(n, "priority", None) is not None for n in eff)                     else "specificity"
                matched = [node_info(n, (*path, n.bid)) for n in ranked
                           if getattr(n, "bid", None) and se._matches_constraint(
                               hands[tr.seat], getattr(n.meaning, "hand", None) if n.meaning
                               else None, shape_patterns=patterns)]
                info = next((x for x in matched if x.bid == bb), None)
                calls.append(Call(tr.seat, tuple(path), bb, info, False, matched, by, tr.rule_id))
            if tr.call != "P":
                path.append(bb)
        auction.append((tr.seat, bb))
        a.add(tr.call)
    board = Board(seed, dealer, hands, calls, auction)
    board.vul = vul
    board.flags = board_flags(board, None)
    if t.fallback_bids:
        board.flags.append(Flag("fallback", "定義檔沒有叫品，由共用收尾補叫："
                                + "、".join(c.reasoning for c in calls
                                           if c.ranked_by == "fallback" and c.bid != "Pass")))
    if "illegal" in t.flags:
        board.flags.append(Flag("insufficient", "樹裡的叫品低於前一叫"))
    if t.skipped:
        board.flags.append(Flag("cannot_run", "；".join(dict.fromkeys(t.skipped))))
    return board


def analyse_seed(doc: Any, bidder: Any, seed: int) -> Board:
    """The general engine on deal ``seed``; dealer and vulnerability follow the seed,
    so ``--show SEED`` replays the same table."""
    d, v = rotation(seed)
    return analyse_general(doc, bidder, se.generate_deal(seed=seed), seed, d, v)


def run(doc_path: str | Path, n: int, seed0: int = 1, dealer: str = "N",
        progress: bool = False, engine: str = "bbdsl") -> tuple[Any, Summary]:
    if engine not in ENGINES:
        raise ValueError(engine)
    doc = load(doc_path)
    s = Summary(str(doc_path))
    s.engine = engine
    bidder = None
    if engine == "general":
        from tcwsim.engine.system import DefinitionBidder
        bidder = DefinitionBidder(doc)
    for i in range(n):
        if bidder is None:
            s.add(analyse(doc, seed0 + i, dealer))
        else:
            s.add(analyse_seed(doc, bidder, seed0 + i))
        if progress and (i + 1) % 1000 == 0:
            print(f"  {i + 1}/{n}", flush=True)
    return doc, s


# --------------------------------------------------------------------------- static

def static_scan(doc: Any) -> dict[str, Any]:
    """What the definition contains that the simulator will not run."""
    nodes = list(walk(doc))
    unchecked: Counter = Counter()
    overrides = 0
    status: Counter = Counter()
    dead_invites: list[NodeInfo] = []
    for p, n in nodes:
        info = node_info(n, p)
        status["預" if info.is_default else info.status] += 1
        for f in info.unchecked:
            unchecked[f] += 1
        overrides += len(getattr(n, "context_overrides", None) or [])
        if info.forcing == "invitational" and not (n.responses or n.continuations):
            dead_invites.append(info)
    return {
        "nodes": len(nodes),
        # an invitation with nothing below it: partner can never accept, so the
        # side always stops there (R3-1; SMP 47, 2/1 75, TCW 5 on 2026-12-06)
        "dead_invites": dead_invites,
        "paths": {p for p, _ in nodes},
        "unchecked": unchecked,
        "overrides": overrides,
        "status": status,
        "defensive": len(getattr(doc, "defensive", None) or []),
        "defense_to": len(getattr(doc, "defense_to", None) or []),
        "conventions": len(getattr(doc, "conventions", None) or {}),
    }
