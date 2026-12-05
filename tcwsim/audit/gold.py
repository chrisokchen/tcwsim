"""Partnership answers ("gold" auctions) checked call by call against the definition.

File format, one case per line, fields separated by " ; ":
  id ; dealer ; North ; South ; East ; West ; expected NS bids (no passes) ; limit ; source
Hands are four suits S H D C separated by spaces, 10 written T, void written "-".
``limit`` = how many expected bids the program can make; later bids are things bbDsl
cannot express (e.g. cue bids) and are not compared. 0 = compare all. East-West pass.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from tcwsim.audit.core import SUITS, se


@dataclass
class GoldResult:
    case: str
    tag: str            # OK | OK* | XX
    want: list[str]
    got: list[str]
    why: str
    source: str


def _hand(txt: str) -> object:
    d = {s: ([] if p == "-" else list(p)) for s, p in zip(SUITS, txt.split())}
    if sum(len(v) for v in d.values()) != 13:
        raise ValueError(f"not 13 cards: {txt}")
    hcp = sum({"A": 4, "K": 3, "Q": 2, "J": 1}.get(c, 0) for v in d.values() for c in v)
    return se.BridgeHand(hcp=hcp, **d)


def check(doc: object, path: str | Path) -> list[GoldResult]:
    out: list[GoldResult] = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        case, dealer, n, s, e, w, want_s, lim_s, src = [x.strip() for x in line.split(" ; ")]
        hs = [_hand(x) for x in (n, s, e, w)]
        cards = {(su, c) for h in hs for su in SUITS for c in getattr(h, su)}
        if len(cards) != 52:
            raise ValueError(f"{case}: the four hands do not make one deck")
        r = se.simulate_deal(doc, deal=se.Deal(north=hs[0], south=hs[1], east=hs[2], west=hs[3]),
                             dealer=dealer)
        opp = [x.bid for x in r.auction if x.seat in "EW" and x.bid != "Pass"]
        got = [x.bid for x in r.auction if x.seat in "NS" and x.bid != "Pass"]
        want = want_s.split()
        lim = int(lim_s)
        cmp_ = want[:lim] if lim else want
        if opp:
            tag, why = "XX", "東西沒有 Pass：" + " ".join(opp)
        elif got == want:
            tag, why = "OK", ""
        elif lim and got == cmp_:
            tag, why = "OK*", f"之後 {' '.join(want[lim:])} 是 v0.3 寫不出的叫品"
        else:
            k = min(len(got), len(cmp_))
            i = next((j for j in range(k) if got[j] != cmp_[j]), k)
            tag = "XX"
            why = (f"第 {i + 1} 叫不同：標準 {cmp_[i] if i < len(cmp_) else '（結束）'}，"
                   f"引擎 {got[i] if i < len(got) else '（Pass）'}")
        out.append(GoldResult(case, tag, want, got, why, src))
    return out
