"""Paired team-match runner (plan M9).

Design: on every deal East opens 1NT. In room 1 North-South defend with method A, in
room 2 with method B; East-West use the same fixed 1NT system in both rooms. The
result of the board for team A is IMPs(NS score with A - NS score with B). This is
exactly the board swing between two teams that differ only in their 1NT defence.

Double-dummy tables are computed once per deal set and cached under ``runs/cache``.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from tcwsim.bidding.engine import Board, bid_board
from tcwsim.dd.score import contract_score
from tcwsim.dd.solver import dd_tables
from tcwsim.deal.dealer import Dealer, east_opens_after
from tcwsim.hand.evaluate import deal_hands
from tcwsim.sanity.checker import check

# dealer East; vulnerability cycles over boards 2, 6, 10, 14 (NS, EW, both, none)
VUL_CYCLE = [(True, False), (False, True), (True, True), (False, False)]
CACHE = Path("runs/cache")


@dataclass
class DealSet:
    weak_nt: bool
    seed: int
    deals: list[str]
    dd: list[dict[str, dict[str, int]]]

    def vul(self, k: int) -> tuple[bool, bool]:
        return VUL_CYCLE[k % 4]


def _validate(deals: list[str], dd: list[dict], n: int, path: Path) -> None:
    """A cache must hold exactly n deals, each with a full 4 x 5 DD table."""
    if len(deals) != n or len(dd) != n:
        raise ValueError(f"{path}: {len(deals)} deals / {len(dd)} tables, expected {n}")
    for k, t in enumerate(dd):
        if sorted(t) != list("ENSW") or any(sorted(t[s]) != sorted("CDHSN") for s in t):
            raise ValueError(f"{path}: deal {k} has an incomplete DD table")


def load_deals(n: int, weak_nt: bool, seed: int, prior: int = 0) -> DealSet:
    """East 1NT deals (strong 15-17 or weak 12-14, balanced) with DD tables, cached.

    ``prior`` = number of passes before East's opening (0-3): the passers hold no
    opening under ``would_open``. The auction itself still starts with East; earlier
    passes only shape the other hands (the engine draws no passed-hand inferences).

    The cache records a digest of the deals and the DDS version; a cache that does
    not match (wrong count, missing cells, other digest) is an error, never a
    silently shorter deal set."""
    tag = f"{n}-{weak_nt}-{seed}" + (f"-p{prior}" if prior else "")  # prior 0: old key
    key = hashlib.sha1(tag.encode()).hexdigest()[:12]
    path = CACHE / f"deals-{key}.json"
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        _validate(data["deals"], data["dd"], n, path)
        digest = _digest(data["deals"])
        if data.get("digest", digest) != digest:
            raise ValueError(f"{path}: deal digest mismatch")
        return DealSet(weak_nt, seed, data["deals"], data["dd"])
    lo, hi = (12, 14) if weak_nt else (15, 17)
    deals = Dealer(seed=seed).deal(n, east_opens_after(prior, lo, hi))
    dd = dd_tables(deals)
    _validate(deals, dd, n, path)
    CACHE.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"deals": deals, "dd": dd, "digest": _digest(deals),
                               "dds": _dds_version()}), encoding="utf-8")
    tmp.replace(path)  # atomic: an interrupted run leaves no half-written cache
    return DealSet(weak_nt, seed, deals, dd)


def _digest(deals: list[str]) -> str:
    return hashlib.sha256("|".join(deals).encode()).hexdigest()[:16]


def _dds_version() -> str:
    from importlib.metadata import version

    return f"endplay {version('endplay')}"


@dataclass
class MethodResult:
    code: str
    ns_score: np.ndarray  # NS score per deal (double dummy)
    contracts: list[str]
    entered: np.ndarray  # bool: North-South made an entry call
    flags: dict[str, int]
    entries: list[str]  # the entry call per deal ("" if none)
    auctions: list[str]  # full auction per deal
    first_ns: list[str]  # North-South's first non-pass call, "seat:call@index" ("" if none)


def play(ds: DealSet, code: str) -> MethodResult:
    scores = np.zeros(len(ds.deals), dtype=np.int32)
    contracts: list[str] = []
    entered = np.zeros(len(ds.deals), dtype=bool)
    flags: dict[str, int] = {}
    entries: list[str] = []
    auctions: list[str] = []
    first_ns: list[str] = []
    for k, (pbn, dd) in enumerate(zip(ds.deals, ds.dd)):
        ns_vul, ew_vul = ds.vul(k)
        st = bid_board(Board(deal_hands(pbn), code, weak_nt=ds.weak_nt, ns_vul=ns_vul,
                             ew_vul=ew_vul))
        if st.status != "complete":
            raise RuntimeError(f"{code} deal {k}: auction not finished: {st.auction.calls}")
        entered[k] = st.entry is not None
        i = st.first_ns
        first_ns.append(f"{st.auction.seat_of(i)}:{st.auction.calls[i]}@{i}" if i is not None
                        else "")
        entries.append(f"{st.over}:{st.entry}" if st.entry else "")
        auctions.append(" ".join(st.auction.calls))
        for f in check(st):
            flags[f.code] = flags.get(f.code, 0) + 1
        c = st.auction.contract()
        if c is None:
            contracts.append("P")
            continue
        tricks = dd[c.declarer][c.strain]
        vul = ns_vul if c.declarer in "NS" else ew_vul
        s = contract_score(c.level, c.strain, c.doubled, vul, tricks)
        scores[k] = s if c.declarer in "NS" else -s
        contracts.append(f"{c.level}{c.strain}{'X' * c.doubled} {c.declarer}")
    return MethodResult(code, scores, contracts, entered, flags, entries, auctions,
                        first_ns)
