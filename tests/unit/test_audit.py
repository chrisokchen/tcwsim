"""System audit (tcwsim.audit) on a tiny bbDsl definition with planted problems."""

from __future__ import annotations

import pytest

pytest.importorskip("bbdsl")

from tcwsim.audit import core, gold, report

# After 1♠: 2NT (12+, ♠4+) is tried before 4♠ with the same condition, so 4♠ can never
# be bid (shadowed). 2♣ is game forcing with no continuation (a gap). 1NT is a working
# default fallback. 2♠ carries a suit-quality condition bbDsl does not check.
DOC = """
bbdsl: "0.3"
system:
  name: {zh-TW: 測試}
openings:
  - bid: 1S
    meaning:
      description: {zh-TW: 五張 ♠}
      hand: {hcp: {min: 12, max: 21}, spades: {min: 5}}
      notes: {status: 原, source: §1}
    responses:
      - bid: 2NT
        priority: 10
        meaning:
          description: {zh-TW: 四張支持 GF}
          hand: {hcp: {min: 12}, spades: {min: 4}}
          forcing: game
          notes: {status: 補, source: §2}
        continuations:
          - bid: 4S
            priority: 10
            meaning:
              description: {zh-TW: 要打}
              forcing: signoff
              notes: {status: 預, source: §23}
      - bid: 4S
        priority: 20
        meaning:
          description: {zh-TW: 四張支持，進局}
          hand: {hcp: {min: 12}, spades: {min: 4}}
          forcing: signoff
          notes: {status: 補, source: §2}
      - bid: 2S
        priority: 30
        meaning:
          description: {zh-TW: 三張支持}
          hand: {hcp: {min: 6, max: 11}, spades: {min: 3}, suit_quality: {spades: {top3_honors: {min: 1}}}}
          notes: {status: 原, source: §3}
      - bid: 2C
        priority: 40
        meaning:
          description: {zh-TW: 自然 GF}
          hand: {hcp: {min: 12}}
          forcing: game
          notes: {status: 原, source: §4}
      - bid: 1NT
        priority: 50
        meaning:
          description: {zh-TW: 其他}
          notes: {status: 預, source: §23}
"""

NORTH = "AKJ32 Q9 A95 Q83"          # 1♠, 16 HCP


def hand(txt: str):
    s = dict(zip(core.SUITS, ([] if p == "-" else list(p) for p in txt.split())))
    hcp = sum({"A": 4, "K": 3, "Q": 2, "J": 1}.get(c, 0) for v in s.values() for c in v)
    return core.se.BridgeHand(hcp=hcp, **s)


def deal(south: str, east: str, west: str):
    return core.se.Deal(north=hand(NORTH), south=hand(south), east=hand(east), west=hand(west))


@pytest.fixture(scope="module")
def doc(tmp_path_factory):
    p = tmp_path_factory.mktemp("audit") / "t.bbdsl.yaml"
    p.write_text(DOC, encoding="utf-8")
    return core.load(p)


# South 14 HCP, four spades: 2NT, and 4♠, 2♣ and 1NT also match.
FIT = deal("Q954 AK3 KJ2 J42", "T7 J8742 Q87 AK5", "86 T65 T643 T976")
# South 15 HCP, two spades: 2♣ GF, North has no continuation -> stops below game.
NOFIT = deal("54 AK32 KJ2 KJ42", "QT76 J874 Q87 A5", "98 T65 T643 T976")


def test_chosen_node_and_matches(doc):
    b = core.analyse_deal(doc, FIT, seed=0)
    assert b.ns_bids == ["1S", "2NT", "4S"]
    resp = b.calls[1]
    assert resp.node.bid == "2NT" and resp.ranked_by == "priority"
    assert [m.bid for m in resp.matches] == ["2NT", "4S", "2C", "1NT"]
    assert resp.matches[0].bid == resp.bid
    assert b.calls[2].node.is_default


def test_gap_found(doc):
    b = core.analyse_deal(doc, NOFIT, seed=0)
    assert b.ns_bids == ["1S", "2C"]
    assert next(f.code for f in b.flags) == "forcing_stop"


def test_shadowed_and_pairs(doc):
    s = core.Summary("t")
    s.add(core.analyse_deal(doc, FIT, seed=1))
    s.add(core.analyse_deal(doc, FIT, seed=2))
    s.add(core.analyse_deal(doc, FIT, seed=3))
    shadowed = {info.path: (m, ch) for info, m, ch in s.shadowed()}
    assert shadowed[("1S", "4S")] == (3, 0)
    keys = {(p.winner.bid, p.loser.bid) for p in s.pairs.values()}
    assert ("2NT", "4S") in keys and ("2NT", "2C") in keys
    assert ("2NT", "1NT") not in keys            # a working-default fallback is not a rival
    assert s.default_boards == 3


def test_static_scan(doc):
    st = core.static_scan(doc)
    assert st["nodes"] == 7
    assert st["unchecked"]["suit_quality"] == 1


INVITE = """
bbdsl: "0.3"
system:
  name: {zh-TW: 邀請}
openings:
  - bid: 1NT
    meaning: {hand: {hcp: {min: 15, max: 17}}}
    responses:
      - bid: 2NT
        meaning: {description: {zh-TW: 邀局}, hand: {hcp: {min: 8, max: 9}}, forcing: invitational}
      - bid: 3S
        meaning: {description: {zh-TW: 邀局}, hand: {spades: {min: 6}}, forcing: invitational}
        continuations:
          - bid: 4S
            meaning: {hand: {hcp: {min: 16}}}
"""


def test_invitation_with_nothing_below_is_listed(tmp_path):
    p = tmp_path / "inv.bbdsl.yaml"
    p.write_text(INVITE, encoding="utf-8")
    d = core.load(p)
    st = core.static_scan(d)
    assert [i.path for i in st["dead_invites"]] == [("1NT", "2NT")]   # 3♠ can be accepted
    s = core.Summary(str(p))
    for seed in range(1, 6):
        s.add(core.analyse(d, seed))
    text = report.render(s, d)
    assert "邀請之後沒有任何續叫（1 個叫品）" in text and "1NT–2NT" in text


def test_report_and_reviewed(doc, tmp_path):
    s = core.Summary("t")
    for i in range(1, 4):
        s.add(core.analyse_deal(doc, FIT, seed=i))
    s.add(core.analyse_deal(doc, NOFIT, seed=9))
    text = report.render(s, doc)
    assert "停在迫叫叫品（1 副）" in text and "1♠–4♠" in text
    accepted = {("1♠", "2NT", "4♠"): "測試", ("1♠", "2NT", "2♣"): "測試"}
    text2 = report.render(s, doc, reviewed=accepted)
    assert "已審 2 組不列" in text2
    f = tmp_path / "r.txt"
    f.write_text("# 註解\n1♠ ; 2NT ; 4♠ ; 有支持先 2NT\n", encoding="utf-8")
    assert report.load_reviewed(f) == {("1♠", "2NT", "4♠"): "有支持先 2NT"}


def test_gold(doc, tmp_path):
    f = tmp_path / "g.txt"
    f.write_text(
        "# x\n"
        "A ; N ; AKJ32 Q9 A95 Q83 ; Q954 AK3 KJ2 J42 ; T7 J8742 Q87 AK5 ; 86 T65 T643 T976"
        " ; 1S 4S ; 0 ; 想要直接 4♠\n"
        "B ; N ; AKJ32 Q9 A95 Q83 ; Q954 AK3 KJ2 J42 ; T7 J8742 Q87 AK5 ; 86 T65 T643 T976"
        " ; 1S 2NT 4S 6S ; 3 ; 之後寫不出\n", encoding="utf-8")
    r = gold.check(doc, f)
    assert [x.tag for x in r] == ["XX", "OK*"]
    assert "第 2 叫不同" in r[0].why


def test_matches_agree_with_engine_on_random_deals(doc):
    # the replay must pick what bbDsl's simulator picked, or the audit describes another auction
    for seed in range(200):
        b = core.analyse(doc, seed)
        for c in b.calls:
            if not c.opening and c.bid != "Pass":
                assert c.matches and c.matches[0].bid == c.bid


# ------------------------------------------------------- general engine (R2-10)
@pytest.fixture(scope="module")
def bidder(doc):
    from tcwsim.engine.system import DefinitionBidder
    return DefinitionBidder(doc)


def test_general_engine_matches_the_same_nodes(doc, bidder):
    b = core.analyse_general(doc, bidder, FIT, seed=0)
    assert b.ns_bids == ["1S", "2NT", "4S"]
    assert [m.bid for m in b.calls[1].matches] == ["2NT", "4S", "2C", "1NT"]
    assert b.calls[2].node.is_default and not b.flags


def test_general_engine_flags_the_missing_continuation(doc, bidder):
    b = core.analyse_general(doc, bidder, NOFIT, seed=0)
    assert b.ns_bids[:2] == ["1S", "2C"] and len(b.ns_bids) > 2   # North owes a call
    assert [f.code for f in b.flags][:1] == ["fallback"]
    fb = next(c for c in b.calls if c.ranked_by == "fallback")
    assert fb.seat == "N" and fb.node is None


def test_general_engine_equals_bbdsl_from_north_without_vulnerability(doc, bidder):
    for seed in range(200):
        old = core.analyse(doc, seed)
        new = core.analyse_general(doc, bidder, core.se.generate_deal(seed=seed), seed)
        if any(f.code == "fallback" for f in new.flags):
            assert any(f.code == "forcing_stop" for f in old.flags)
            continue
        assert new.ns_bids == old.ns_bids, seed
        assert [[m.bid for m in c.matches] for c in new.calls] == \
            [[m.bid for m in c.matches] for c in old.calls], seed


def test_general_engine_rotates_by_seed_and_reports(doc):
    assert [core.rotation(i) for i in (0, 1, 4, 17)] == [
        ("N", "none"), ("E", "none"), ("N", "NS"), ("E", "none")]
    s = core.Summary("t", engine="general")
    from tcwsim.engine.system import DefinitionBidder
    bd = DefinitionBidder(doc)
    for seed in range(40):
        s.add(core.analyse_seed(doc, bd, seed))
    text = report.render(s, doc)
    assert "發牌者與身價隨種子輪替" in text and "欠一叫但定義檔沒有叫品" in text
    assert "--engine general --show" in text
    out = report.show(doc, 5, engine="general")
    assert out.startswith("種子 5，E 發牌，身價 NS")
