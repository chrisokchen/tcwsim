"""R2-7: worked examples of a system text as gold auctions."""

from pathlib import Path

import pytest

from tcwsim.audit import examples as E

TEXT = """## 19. 範例

#### 例 1｜第三家輕開

北家先叫並開叫，南北有身價（範例假設）。

```
北  ♠4 3 2   ♥Q J 5 4   ♦J 5 4   ♣6 5 4     4 點
南  ♠K Q 9 8 5   ♥K 3 2   ♦Q 3 2   ♣3 2   10 點
```

| 次序 | 北 | 東 | 南 | 西 |
| --- | --- | --- | --- | --- |
| 1 | P | P | 1♠ | P |
| 2 | 甲：P／乙：2♠ | = |  |  |

#### 例 2｜敵方介入

東家先叫並開叫，雙無身價（範例假設）。

```
北  ♠4 3 2   ♥Q J 5 4   ♦J 5 4   ♣6 5 4
南  ♠K Q 9 8 5   ♥K 3 2   ♦Q 3 2   ♣3 2
```

| 次序 | 北 | 東 | 南 | 西 |
| --- | --- | --- | --- | --- |
| 1 |  | 1NT | P | P |
| 2 | P |  |  |  |

## 20. 速查
"""


def test_parse():
    a, b = E.parse(TEXT)
    assert (a.num, a.dealer, a.vul, a.contested) == ("1", "N", "NS", False)
    assert a.south.pbn() == "KQ985.K32.Q32.32"
    assert a.calls == [["P"], ["P"], ["1S"], ["P"], ["P", "2S"], ["P"]]
    assert (b.dealer, b.contested, b.calls[0]) == ("E", True, ["1N"])


def test_replay_accepts_alternatives():
    from tcwsim.engine.system import DefinitionBidder
    toy = DefinitionBidder.load(Path(__file__).parents[1] / "fixtures" / "toy-seats.bbdsl.yaml")
    r = E.replay(E.parse(TEXT)[0], toy)
    assert r.table.calls == ["P", "P", "1S", "P", "P", "P"] and r.match
    longer = E.parse(TEXT)[0]
    longer.calls += [["P"], ["P"]]                  # 長度不同要算不符
    r = E.replay(longer, toy)
    assert not r.match and r.first_diff == 6


def _tcw():
    bbdsl = pytest.importorskip("bbdsl")
    root = Path(bbdsl.__file__).resolve().parents[1] / "systems"
    if not (root / "tcw" / "TCW-v1.3.md").exists():
        pytest.skip("bbDsl repo 的 systems/ 不在（不是可編輯安裝）")
    return root


def test_tcw_examples():
    """TCW v1.3 §19：計畫門檻 28/35。已知不同的 5 例：例 6（條文要「可靠擋」，bbDsl 把 Qxx
    算擋）、例 16（2/1 後 ♠ 半堅固叫 2♠：套質不執行）、例 18、19、26（滿貫工具未轉寫）。"""
    from tcwsim.engine.system import DefinitionBidder
    root = _tcw()
    exs = [e for e in E.parse((root / "tcw" / "TCW-v1.3.md").read_text(encoding="utf-8"))
           if not e.contested]
    b = DefinitionBidder.load(root / "tcw-v1.3.bbdsl.yaml")
    bad = {e.num for e in exs if not E.replay(e, b).match}
    assert len(exs) == 35
    assert bad == {"6", "16", "18", "19", "26"}
