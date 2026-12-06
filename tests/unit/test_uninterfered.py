"""R2: uninterfered auctions from any dealer (public toy system, no TCW content)."""

import random
from pathlib import Path

import pytest
from bbdsl.core import sim_engine as se

from tcwsim.bidding.auction import Auction
from tcwsim.engine.hand import Hand
from tcwsim.engine.system import DefinitionBidder
from tcwsim.engine.uninterfered import FALLBACK, bid_table, context, fallback_call
from tcwsim.report import records as R

TOY = Path(__file__).parents[1] / "fixtures" / "toy-seats.bbdsl.yaml"
WEAK = "432.QJ54.J54.654"        # 4 點


@pytest.fixture(scope="module")
def toy():
    return DefinitionBidder.load(TOY)


def deal(**seats):
    rest = {"N": WEAK, "E": "AKQJ.A.A.AKQJT98", "S": WEAK, "W": WEAK}
    rest.update(seats)
    return {s: Hand.from_pbn(rest[s]) for s in "NESW"}


def calls(t):
    return " ".join(t.calls)


def test_third_seat_light_opening(toy):
    h = deal(S="KQ985.K32.Q32.32")                  # 10 點，五張 ♠
    t = bid_table(h, toy, dealer="N")
    assert calls(t) == "P P 1S P P P"
    assert t.opening_seat == 3 and str(t.contract) == "1♠ S"
    t = bid_table(h, toy, dealer="S")               # 第一家：10 點不開
    assert calls(t) == "P P P P" and t.contract is None


def test_passed_responder_uses_its_own_raise(toy):
    h = deal(S="AQ985.K32.KQ2.32", N="K32.QJ43.A54.654")   # 南 14 點；北 10 點三張 ♠
    t = bid_table(h, toy, dealer="W")               # 北先 Pass，南第四家開叫
    assert calls(t) == "P P P 1S P 2C P 4S P P P"
    assert t.trace[5].rule_id == "1S/2C" and t.trace[5].meaning == "已 Pass 者的限制加叫"
    assert t.state == R.DONE
    t = bid_table(h, toy, dealer="S")               # 北沒有 Pass 過：一般答叫
    assert calls(t) == "1S P 2S P P P"


def test_vulnerability_override(toy):
    h = deal(N="32.432.KQJ54.432")                  # 6 點，五張 ♦
    assert calls(bid_table(h, toy, dealer="N", vul="EW")).startswith("2D")
    assert calls(bid_table(h, toy, dealer="N", vul="none")) == "P P P P"
    assert calls(bid_table(h, toy, dealer="N", vul="both")) == "P P P P"


def test_fallback_when_a_forcing_bid_has_no_continuation(toy):
    h = deal(N="AQ985.K32.KQ2.32", S="2.KQ985.K32.Q432")
    t = bid_table(h, toy, dealer="N")
    assert calls(t) == "1S P 2H P 2N P P P"
    fb = t.trace[4]
    assert (fb.layer, fb.rule_id, fb.forcing_before) == ("fallback", f"{FALLBACK}/nt", "one_round")
    assert t.state == R.FALLBACK_DONE and t.fallback_bids == 1
    t = bid_table(h, toy, dealer="N", use_fallback=False)
    assert (t.state, t.reason) == (R.UNSCORABLE, R.FORCING_UNRESOLVED)
    t = bid_table(h, toy, dealer="N", use_fallback=False, mode="legacy")
    assert R.FORCING_UNRESOLVED in t.flags and str(t.contract) == "2♥ S"


def test_unchecked_condition_is_unscorable_in_strict_mode(toy):
    h = deal(N="AQ985.K32.KQ2.32", S="K432.Q32.K32.Q32")   # 南 10 點四張 ♠ → 3♠（套質沒檢查）
    t = bid_table(h, toy, dealer="N")
    assert (t.state, t.reason) == (R.UNSCORABLE, R.UNSUPPORTED)
    assert t.skipped == ["1S/3S:suit_quality"]
    t = bid_table(h, toy, dealer="N", mode="legacy")
    assert calls(t) == "1S P 3S P P P" and R.UNSUPPORTED in t.flags


def test_opening_rules_cannot_see_the_seat(toy):
    """開叫由 selection_rules 決定時，座位覆寫成立也無法執行：要回報。"""
    rules = {"rules": [{"id": "s", "condition": "spades >= 5 && hcp >= 12", "select": "1S"},
                       {"id": "d", "condition": "diamonds >= 6", "select": "2D"}]}
    b = DefinitionBidder(toy.doc.model_copy(update={"selection_rules": rules}))
    h = deal(S="AQ985.K32.KQ2.32")
    assert bid_table(h, b, dealer="S").state == R.DONE           # 第一家：覆寫不成立
    t = bid_table(h, b, dealer="N")                              # 第三家：成立但規則看不到
    assert (t.state, t.reason) == (R.UNSCORABLE, R.UNSUPPORTED)
    assert "1S:1S/meaning" in t.skipped


def test_opening_rules_that_read_the_seat_are_scorable(toy):
    """D2：規則自己寫出座位（seat）時，座位覆寫已由規則表達：可評分。"""
    rules = {"rules": [{"id": "s3", "condition": "seat == 3 && spades >= 5 && hcp >= 10",
                        "select": "1S"},
                       {"id": "s", "condition": "spades >= 5 && hcp >= 12", "select": "1S"},
                       {"id": "d", "condition": "diamonds >= 6", "select": "2D"}]}
    b = DefinitionBidder(toy.doc.model_copy(update={"selection_rules": rules}))
    h = deal(S="KQ985.K32.Q32.32")                  # 10 點，五張 ♠
    t = bid_table(h, b, dealer="N")                 # 第三家
    assert calls(t) == "P P 1S P P P" and t.state == R.DONE and t.skipped == []
    t = bid_table(h, b, dealer="S")                 # 第一家：規則 s3 不成立
    assert calls(t) == "P P P P" and t.state == R.DONE


def test_context_from_the_calls():
    a = Auction(dealer="W")
    for c in ("P", "P", "P"):
        a.add(c)
    c = context(a, "NS", "NS")                       # 南家第四家開叫前
    assert (c.opening_seat, c.responder_passed, c.vulnerability) == (4, True, "us")
    a.add("1S")
    a.add("P")
    c = context(a, "NS", "EW")                       # 北家答叫
    assert (c.opening_seat, c.responder_passed, c.vulnerability) == (4, True, "them")
    assert c.opponent_calls == ("Pass", "Pass", "Pass")


def test_context_names_the_call_just_before():
    a = Auction(dealer="N")
    for c in ("1C", "X"):
        a.add(c)
    c = context(a, "NS", "none")                     # 南家：東家加倍了北家的 1♣
    assert (c.rho_call, c.rho_over) == ("X", "1C")
    a = Auction(dealer="N")
    for c in ("1C", "1D"):
        a.add(c)
    assert (context(a, "NS", "none").rho_call, context(a, "NS", "none").rho_over) == ("1D", "1C")
    assert context(Auction(dealer="N"), "NS", "none").rho_call is None


def test_injected_interference_where_the_definition_is_silent(toy):
    h = deal(S="AQ985.K32.KQ2.32", N="K32.QJ43.A54.654")
    t = bid_table(h, toy, dealer="S", inject={1: "X"})    # 1♠ 被加倍；toy 沒寫 cases
    assert calls(t) == "1S X" and t.state == R.UNSCORABLE and t.reason == R.UNSUPPORTED
    assert t.trace[1].layer == "forced" and t.trace[1].rule_id == "inject"
    assert t.skipped == ["1S/2S:parent/cases"]
    legacy = bid_table(h, toy, dealer="S", inject={1: "X"}, mode="legacy")
    assert calls(legacy).startswith("1S X 2S")             # 舊模式照叫，只記旗標
    with pytest.raises(ValueError):
        bid_table(h, toy, dealer="S", inject={1: "XX"})    # 不合法的注入


@pytest.mark.parametrize("pbn, want", [
    ("AQ985.K32.KQ2.32", "2N"),      # 5332 → NT
    ("AQ9852.K32.K2.32", "2S"),      # 長套
    ("AQ98.K32.KQ32.32", "2N"),      # 4432
    ("AQ98.2.KQ532.432", "3D"),      # 4-5 → ♦（較長）
])
def test_fallback_call(pbn, want):
    a = Auction(dealer="N")
    for c in ("1S", "P", "2H", "P"):
        a.add(c)
    assert fallback_call(Hand.from_pbn(pbn), a)[0] == want


def _hands(d):
    def h(bh):
        return Hand({"S": "".join(bh.spades), "H": "".join(bh.hearts),
                     "D": "".join(bh.diamonds), "C": "".join(bh.clubs)})
    return {"N": h(d.north), "E": h(d.east), "S": h(d.south), "W": h(d.west)}


def test_same_as_bbdsl_simulator_where_supported(toy):
    """R2-6（玩具版）：沒有用收尾、沒有略過條件的牌，和 bbDsl 模擬器逐叫相同。"""
    compared = 0
    for i in range(600):
        dealer, vul = "NESW"[i % 4], R.VULS[(i // 4) % 4]
        d = se.generate_deal(seed=500 + i)
        t = bid_table(_hands(d), toy, dealer, vul, mode="legacy")
        if t.skipped or t.fallback_bids:
            continue
        r = se.simulate_deal(toy.doc, deal=d, dealer=dealer, vulnerability=vul,
                             apply_contexts=True)
        assert t.calls == ["P" if s.bid == "Pass" else s.bid.replace("NT", "N")
                           for s in r.auction], i
        compared += 1
    assert compared > 450


def test_opponents_cards_do_not_matter(toy):
    rng = random.Random(7)
    for i in range(200):
        d = se.generate_deal(seed=9000 + i)
        h = _hands(d)
        swapped = {**h, "E": h["W"], "W": h["E"]}
        dealer = rng.choice("NESW")
        a = bid_table(h, toy, dealer, mode="legacy")
        b = bid_table(swapped, toy, dealer, mode="legacy")
        assert a.calls == b.calls


def test_each_call_replays_from_what_the_bidder_can_see(toy):
    """每一叫都能只用「自己的牌＋之前的叫序＋情境」重算出來（同伴、對手的牌都不給）。"""
    from tcwsim.engine.public import from_bb, to_bb
    checked = 0
    for i in range(300):
        d = se.generate_deal(seed=7000 + i)
        h = _hands(d)
        dealer, vul = "NESW"[i % 4], R.VULS[(i // 4) % 4]
        t = bid_table(h, toy, dealer, vul, mode="legacy")
        a = Auction(dealer=dealer)
        path = []
        for x in t.trace:
            if x.layer == "node":
                sel, _ = toy.choose(h[x.seat], list(path), context(a, "NS", vul))
                assert from_bb(sel.bid) == x.call
                checked += 1
            a.add(x.call)
            if x.seat in "NS" and x.call != "P":
                path.append(to_bb(x.call))
    assert checked > 100


# ------------------------------------------------- 公開的 TCW（AT-02，R2-3）
def _tcw():
    import bbdsl
    f = Path(bbdsl.__file__).resolve().parents[1] / "systems" / "tcw-v1.3.bbdsl.yaml"
    if not f.exists():
        pytest.skip("bbDsl repo 的 systems/ 不在（不是可編輯安裝）")
    return DefinitionBidder.load(f)


def _tcw_deal():
    pbn = {"N": "K32.A32.Q32.AJ32", "E": "AT9.JT9.AJT9.KT9",       # 北 14 點
           "S": "Q54.KQ54.K54.J54", "W": "J876.876.876.876"}       # 南 11 點
    return {k: Hand.from_pbn(v) for k, v in pbn.items()}


def test_tcw_answers_a_double_of_one_club():
    """AT-02：同一副牌，1♣ 被加倍時南家改叫 XX（1♣ 節點的 cases），沒加倍時照常答叫。"""
    b = _tcw()
    plain = bid_table(_tcw_deal(), b, dealer="N")
    assert plain.calls[:3] == ["1C", "P", "1H"] and plain.state == R.DONE
    t = bid_table(_tcw_deal(), b, dealer="N", inject={1: "X"})
    assert t.calls[:3] == ["1C", "X", "XX"]
    assert (t.trace[2].layer, t.trace[2].rule_id) == ("node", "1C/XX")
    assert not [s for s in t.skipped if s.startswith("1C/XX:")]


def test_tcw_overcalls_use_the_cases_and_stop_where_none_is_written():
    b = _tcw()
    t = bid_table(_tcw_deal(), b, dealer="N", inject={1: "1D"})     # 單純插叫
    assert t.calls[:3] == ["1C", "1D", "1H"] and t.trace[2].layer == "node"
    assert t.state == R.UNSCORABLE and t.skipped == ["1C/1H/1NT:parent/cases"]
    t = bid_table(_tcw_deal(), b, dealer="N", inject={1: "2D"})     # 跳叫：1♣ 沒寫
    assert t.calls == ["1C", "2D"] and t.state == R.UNSCORABLE
    assert t.skipped == ["1C/1H:parent/cases"]
