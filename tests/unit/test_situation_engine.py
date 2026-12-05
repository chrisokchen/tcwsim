"""Situation engine (plan R1-5) on the public toy definition.

- first layer equals bbDsl's own simulator (400 deals)
- no peeking: a seat's call does not change when the other three hands are redealt
  (400 boards with North opening 1M, opponents active)
- unsupported conditions, illegal calls, unresolved force, call limit:
  legacy keeps a contract and records a flag; strict makes the table unscorable
- AT-03: a table that stops is not in P; AT-04: A/A zero, label swap, same call with
  a different meaning
"""

from __future__ import annotations

import random
from pathlib import Path

import pytest

pytest.importorskip("bbdsl")

from tcwsim.audit import core
from tcwsim.bidding.auction import Auction
from tcwsim.engine import situation as S
from tcwsim.engine.hand import SUIT_NAME, SUITS, VULS, Hand
from tcwsim.engine.public import Public
from tcwsim.engine.system import DefinitionBidder
from tcwsim.experiment.scoring import pair_board
from tcwsim.experiment.tables import table_run
from tcwsim.report import records as R

TOY = Path(__file__).parent.parent / "fixtures" / "toy.bbdsl.yaml"
RANKS = "AKQJT98765432"


# ------------------------------------------------------------------ helpers
def _variant(tmp_path_factory, name: str, edit) -> DefinitionBidder:
    p = tmp_path_factory.mktemp("toy") / f"{name}.bbdsl.yaml"
    p.write_text(edit(TOY.read_text(encoding="utf-8")), encoding="utf-8")
    return DefinitionBidder.load(p)


def _drop(text: str, tag: str) -> str:
    a = text.index(f"# >>> {tag}")
    b = text.index(f"# <<< {tag}")
    return text[:a] + text[b + len(f"# <<< {tag}"):]


def _no_force_left(text: str) -> str:
    """Candidate: 2NT stays game forcing but opener has no continuation."""
    t = _drop(_drop(text, "cont-S"), "cont-H")
    return t.replace("        continuations:\n          \n", "")


@pytest.fixture(scope="module")
def toy() -> DefinitionBidder:
    return DefinitionBidder.load(TOY)


@pytest.fixture(scope="module")
def noforce(tmp_path_factory) -> DefinitionBidder:
    return _variant(tmp_path_factory, "noforce", _no_force_left)


@pytest.fixture(scope="module")
def reworded(tmp_path_factory) -> DefinitionBidder:
    return _variant(tmp_path_factory, "reworded",
                    lambda t: t.replace("description: {zh-TW: 要打}", "description: {zh-TW: 停在成局}"))


def hand(txt: str) -> Hand:
    """'AKJ32 Q9 A95 Q83' (S H D C, '-' for a void)."""
    return Hand(dict(zip(SUITS, ("" if p == "-" else p for p in txt.split()), strict=True)))


def deal(n: str, e: str, s: str, w: str) -> dict[str, Hand]:
    return {"N": hand(n), "E": hand(e), "S": hand(s), "W": hand(w)}


def random_deal(rng: random.Random, keep: dict[str, Hand] | None = None) -> dict[str, Hand]:
    """Deal at random; seats in ``keep`` keep their hands."""
    keep = keep or {}
    used = {(s, c) for h in keep.values() for s in SUITS for c in h.suits[s]}
    deck = [(s, c) for s in SUITS for c in RANKS if (s, c) not in used]
    rng.shuffle(deck)
    out = dict(keep)
    for seat in "NESW":
        if seat in out:
            continue
        cards, deck = deck[:13], deck[13:]
        out[seat] = Hand({s: "".join(c for c in RANKS if (s, c) in cards) for s in SUITS})
    return out


def opens_1m(h: Hand) -> bool:
    return 12 <= h.hcp <= 21 and max(h.n("S"), h.n("H")) >= 5


def fake_dd(rng: random.Random) -> dict:
    dd = {}
    for strain in "CDHSN":
        ns = rng.randint(4, 12)
        dd.setdefault("N", {})[strain] = dd.setdefault("S", {})[strain] = ns
        dd.setdefault("E", {})[strain] = dd.setdefault("W", {})[strain] = 13 - ns
    return dd


def _pbn(h: dict[str, Hand]) -> str:
    return "N:" + " ".join(h[s].pbn() for s in "NESW")


# ------------------------------------------------------------ bbDsl equality
def test_first_layer_equals_bbdsl(toy):
    """Same calls as bbDsl's simulator (East-West pass) on 400 deals where North opens,
    plus every passed-out deal met on the way."""
    se = core.se
    opened = seed = 0
    while opened < 400:
        d = se.generate_deal(seed=seed)
        seed += 1
        hands = {k: Hand({s: "".join(getattr(getattr(d, n), SUIT_NAME[s])) for s in SUITS})
                 for k, n in zip("NESW", ("north", "east", "south", "west"))}
        want = [("P" if x.bid == "Pass" else x.bid.replace("NT", "N"))
                for x in se.simulate_deal(toy.doc, deal=d, dealer="N").auction]
        got = S.bid_board(hands, toy, 1)
        assert got.calls == want, (seed, want, got.calls)
        opened += got.calls[0] != "P"


# ------------------------------------------------------------------ no peeking
def test_public_view_is_a_copy():
    pub = Public(Auction(dealer="N"), "none")
    v = pub.view()
    v.ns_path.append("1S")
    v.auction.calls.append("1S")
    v.act("E", "overcall")
    assert pub.ns_path == [] and pub.auction.calls == [] and not pub.acts


def test_no_peeking(toy):
    rng = random.Random(20261205)
    boards = checked = interfered = 0
    while boards < 400:
        hands = random_deal(rng)
        if not opens_1m(hands["N"]):
            continue
        boards += 1
        vul, style = VULS[boards % 4], ("保守", "積極")[boards % 2]
        run = S.bid_board(hands, toy, 2, vul, style)
        interfered += run.interfered
        a = Auction(dealer="N")
        for i in range(1, len(run.calls)):
            seat = a.seat_of(i)
            other = random_deal(rng, keep={seat: hands[seat]})
            got = S.next_call(other, toy, 2, vul, style, run.calls[:i])
            assert got == run.calls[i], (_pbn(hands), vul, style, run.calls, i, got)
            checked += 1
    assert interfered > 40 and checked > 2000


# ------------------------------------------------- flags: legacy vs strict
NORTH = "AKJ32 Q9 A95 Q83"            # 1S, 16 HCP
EAST = "T7 J8742 Q87 AK5"             # passes over 1S in both styles (hcp 10, 5 hearts: 2-level needs 12)
WEST = "86 T65 T643 T976"


def test_unsupported_condition_flagged(toy):
    # South 10 HCP, four spades without a top honour: bbDsl ignores the suit-quality
    # condition and picks 3S anyway, so the choice cannot be trusted
    h = deal(NORTH, EAST, "8754 AK3 KJ2 J42", WEST)
    leg = S.bid_board(h, toy, 1)
    assert leg.calls[2] == "3S" and R.UNSUPPORTED in leg.flags and leg.state == R.DONE
    st = S.bid_board(h, toy, 1, mode="strict")
    assert st.state == R.UNSCORABLE and st.reason == R.UNSUPPORTED and st.contract is None


def test_unchecked_node_below_a_definite_hit_is_fine(toy):
    # 13 HCP, four spades: 2NT (checked, ranked first) is chosen; 3S below it carries
    # the unchecked field but cannot change the call
    h = deal(NORTH, EAST, "Q954 AK3 KJ2 J42", WEST)
    st = S.bid_board(h, toy, 1, mode="strict")
    assert st.calls[:3] == ["1S", "P", "2N"] and not st.flags and st.state == R.DONE


class IllegalHook:
    def after_prefix(self, pub): ...
    def before(self, pub, seat, me, mem): return None

    def after(self, pub, seat, me, mem, call):
        return "1C" if seat == "S" else call        # always too low after 1S


def test_illegal_call(toy):
    h = deal(NORTH, EAST, "Q954 AK3 KJ2 J42", WEST)
    leg = S.bid_board(h, toy, 1, hooks=IllegalHook())
    t = leg.trace[2]
    assert (t.intent, t.call, t.legal, t.disposition) == ("1C", "P", False, "coerced_pass")
    assert R.ILLEGAL in leg.flags and leg.contract is not None
    st = S.bid_board(h, toy, 1, mode="strict", hooks=IllegalHook())
    assert st.state == R.UNSCORABLE and st.reason == R.ILLEGAL
    assert st.trace[-1].disposition == "stopped"


class Climb:
    """North and South bid the next bid up, East and West pass: 35 bids take 70 calls."""
    def after_prefix(self, pub): ...

    def before(self, pub, seat, me, mem):
        if seat in "EW":
            return "P", "climb"
        last = pub.auction.last_bid()
        bids = [f"{lv}{s}" for lv in range(1, 8) for s in "CDHSN"]
        i = bids.index(last[0]) + 1 if last else 0
        return bids[i], "climb"

    def after(self, pub, seat, me, mem, call): return call


def test_call_limit(toy):
    h = deal(NORTH, EAST, "Q954 AK3 KJ2 J42", WEST)
    leg = S.bid_board(h, toy, 1, hooks=Climb())
    assert len(leg.calls) == S.CALL_LIMIT and R.CALL_LIMIT in leg.flags
    assert leg.state == R.DONE and leg.contract is not None
    st = S.bid_board(h, toy, 1, mode="strict", hooks=Climb())
    assert st.state == R.UNSCORABLE and st.reason == R.CALL_LIMIT


# ------------------------------------------------------------------- AT-03
def _tables(run_by_vul: dict, dd, pbn, arm, mode):
    return [table_run(run_by_vul[v], dd=dd, vul=v, pbn=pbn, arm=arm, layer=1, style="-",
                      mode=mode) for v in VULS]


def test_at03_stopped_table_not_in_p(toy, noforce):
    h = deal(NORTH, EAST, "Q954 AK3 KJ2 J42", WEST)
    dd = fake_dd(random.Random(1))
    pbn = _pbn(h)
    for mode in ("strict", "legacy"):
        base = _tables({v: S.bid_board(h, toy, 1, mode=mode) for v in VULS}, dd, pbn, "A", mode)
        cand = _tables({v: S.bid_board(h, noforce, 1, mode=mode) for v in VULS}, dd, pbn, "B", mode)
        assert base[0].calls == ["1S", "P", "2N", "P", "4S", "P", "P", "P"]
        assert cand[0].calls[:4] == ["1S", "P", "2N", "P"]
        assert cand[0].trace[4].call == "P" and cand[0].trace[4].forcing_before == "game"
        pb = pair_board(base, cand)
        if mode == "strict":
            assert all(t.reason == R.FORCING_UNRESOLVED for t in cand)
            assert not pb.complete and pb.d_mean is None
            assert all(c.reason == f"B:{R.FORCING_UNRESOLVED}" for c in pb.cells)
            assert pb.bounds() == (-24.0, 24.0)
        else:
            # legacy keeps the old behaviour (2NT played) and only records the flag
            assert pb.complete and cand[0].contract == "2N"
            assert R.FORCING_UNRESOLVED in S.bid_board(h, noforce, 1).flags


# ------------------------------------------------------------------- AT-04
def _boards(n: int, seed: int):
    rng = random.Random(seed)
    out = []
    while len(out) < n:
        hands = random_deal(rng)
        if opens_1m(hands["N"]):
            out.append((hands, fake_dd(rng), rng.choice(("保守", "積極"))))
    return out


def _arm(bidder, arm, hands, dd, style):
    pbn = _pbn(hands)
    return [table_run(S.bid_board(hands, bidder, 2, v, style), dd=dd, vul=v, pbn=pbn,
                      arm=arm, layer=2, style=style, mode="legacy") for v in VULS]


def test_at04_a_against_a_is_zero(toy):
    for hands, dd, style in _boards(60, 4):
        pb = pair_board(_arm(toy, "A", hands, dd, style), _arm(toy, "A'", hands, dd, style))
        assert pb.complete and pb.d_mean == 0 and pb.first_diff is None


def test_at04_label_swap_negates(toy, noforce):
    nonzero = 0
    for hands, dd, style in _boards(150, 5):
        a = _arm(toy, "A", hands, dd, style)
        b = _arm(noforce, "B", hands, dd, style)
        ab, ba = pair_board(a, b), pair_board(b, a)
        assert ab.d_mean == -ba.d_mean
        assert [c.d for c in ab.cells] == [-c.d for c in ba.cells]
        nonzero += ab.d_mean != 0
    assert nonzero > 0


def test_at04_same_call_different_meaning(toy, reworded):
    seen = 0
    for hands, dd, style in _boards(150, 6):
        a = _arm(toy, "A", hands, dd, style)
        b = _arm(reworded, "R", hands, dd, style)
        pb = pair_board(a, b)
        assert pb.d_mean == 0 and pb.first_diff is None
        ma = [t.meaning for t in a[0].trace]
        mb = [t.meaning for t in b[0].trace]
        if ma != mb:
            seen += 1
            assert a[0].calls == b[0].calls
    assert seen > 0
