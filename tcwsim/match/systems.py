"""Whole-system comparison, match format A (plan R3-3; PRD SYS-01 甲).

Random deals. Board i has dealer NESW[i % 4] and vulnerability VULS[(i // 4) % 4]
(the rotation of ``tcwsim audit --engine general``). North-South bid the board
once with each system while East-West pass throughout (uninterfered engine,
strict mode); every table is scored double dummy from North-South's side.

One vulnerability per board, the rotated one (decision 2026-12-06, plan R3). For
whole-system comparisons this replaces PRD §9.1's mean over the four
vulnerabilities: R2-9 measured that bidding all four cuts the boards needed by
about 4% and costs about 29% more time. Variant studies keep §9.1.

The value of a board for systems A and B is IMP(score_B - score_A): subtract
the raw scores first, then convert (§9.1). The deals are natural, so the result
per 24 boards is 24 x the mean board value.

Results are written in shards (``boards-0000.jsonl`` ...) next to ``run.json``,
which holds the fingerprint (seed, board count, shard size, definition hashes,
fallback version). A rerun with the same fingerprint plays only the missing
shards; a different fingerprint is refused. Double-dummy tables go through the
shared :class:`~tcwsim.experiment.pool.DDCache`, so a later run on the same deals
does not solve them again.
"""

from __future__ import annotations

import json
import math
import os
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from tcwsim.deal.dealer import Dealer
from tcwsim.engine import uninterfered as U
from tcwsim.engine.hand import parse_deal
from tcwsim.engine.system import DefinitionBidder
from tcwsim.experiment.manifest import sha256_file
from tcwsim.experiment.pool import DDCache
from tcwsim.experiment.scoring import MissingDD, score_contract
from tcwsim.report import records as R

FORMAT = "match-a/1"
SHARD = 2000
SEATS = "NESW"
DD_CACHE = Path("runs/cache/dd")


class FingerprintMismatch(RuntimeError):
    """The output folder holds a run with different settings or definitions."""


def rotation(i: int) -> tuple[str, str]:
    """(dealer, vulnerability) of board ``i``."""
    return SEATS[i % 4], R.VULS[(i // 4) % 4]


@dataclass
class MatchSpec:
    systems: dict[str, str]          # name -> definition path
    n: int
    seed: int
    shard: int = SHARD

    def fingerprint(self) -> dict[str, Any]:
        return {"format": FORMAT, "seed": self.seed, "n": self.n, "shard": self.shard,
                "mode": "strict", "fallback": U.FALLBACK, "vul": "rotated",
                "systems": {k: sha256_file(p) for k, p in self.systems.items()}}


def table_record(t: U.Table, dd: dict, vul: str) -> dict[str, Any]:
    """What is kept of one table: enough to score, classify and replay it."""
    side = [tr for tr in t.trace if tr.layer in ("node", "fallback")]
    score = None
    if t.state != R.UNSCORABLE:
        try:
            score = score_contract(t.contract, dd, vul)
        except MissingDD:
            score = None
    c = t.contract
    return {"calls": " ".join(t.calls), "state": t.state, "reason": t.reason,
            "contract": None if c is None else [c.level, c.strain, c.doubled, c.declarer],
            "score": score,
            "layers": "".join(_layer(tr) for tr in side),
            "rules": [tr.rule_id for tr in side],
            "status": [tr.status for tr in side],
            "skipped": t.skipped[:5]}


def _layer(tr: R.CallTrace) -> str:
    """n = the definition's call; p = a pass because the definition says nothing
    and nobody owes a call (the auction may end there); f = the shared fallback
    filled a call that was owed."""
    if tr.layer == "node":
        return "n"
    return "p" if tr.rule_id.endswith(("/leaf", "/no_match")) else "f"


def _check(out: Path, spec: MatchSpec) -> None:
    fp = spec.fingerprint()
    meta = out / "run.json"
    if meta.exists():
        old = json.loads(meta.read_text(encoding="utf-8"))["fingerprint"]
        if old != fp:
            diff = sorted(k for k in set(old) | set(fp) if old.get(k) != fp.get(k))
            raise FingerprintMismatch(f"{out} holds a different run ({', '.join(diff)}); "
                                      "use another folder")
        return
    meta.write_text(json.dumps({"fingerprint": fp, "paths": spec.systems},
                               ensure_ascii=False, indent=1), encoding="utf-8")


def run(spec: MatchSpec, out: str | Path, dd_dir: str | Path | None = None,
        solver: Callable | None = None,
        progress: Callable[[int, int], None] | None = None) -> list[Path]:
    """Play every missing shard; return all shard paths."""
    if len(spec.systems) < 2:
        raise ValueError("a match needs at least two systems")
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    _check(out, spec)
    deals = Dealer(spec.seed).deal(spec.n)
    cache = DDCache.open(Path(dd_dir) if dd_dir else DD_CACHE)
    bidders = {k: DefinitionBidder.load(Path(p)) for k, p in spec.systems.items()}
    paths = []
    for k in range(math.ceil(spec.n / spec.shard)):
        p = out / f"boards-{k:04d}.jsonl"
        paths.append(p)
        if p.exists():
            continue
        lo, hi = k * spec.shard, min(spec.n, (k + 1) * spec.shard)
        dds = cache.ensure(deals[lo:hi], solver=solver)
        tmp = p.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8", newline="\n") as fh:
            for i in range(lo, hi):
                pbn = deals[i]
                dealer, vul = rotation(i)
                dd, hands = dds[pbn], parse_deal(pbn)
                rec = {"i": i, "pbn": pbn, "dealer": dealer, "vul": vul, "dd": dd,
                       "t": {name: table_record(U.bid_table(hands, b, dealer, vul,
                                                            mode="strict"), dd, vul)
                             for name, b in bidders.items()}}
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        os.replace(tmp, p)
        for b in bidders.values():
            b._cache.clear()             # keys hold whole hands: no reuse across shards
        if progress:
            progress(k, hi)
    return paths


def load(out: str | Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """(run.json, boards in order). Missing shards are an error: a partial run
    would be reported as if it were complete."""
    out = Path(out)
    meta = json.loads((out / "run.json").read_text(encoding="utf-8"))
    fp = meta["fingerprint"]
    want = math.ceil(fp["n"] / fp["shard"])
    shards = sorted(out.glob("boards-*.jsonl"))
    if len(shards) != want:
        raise FileNotFoundError(f"{out}: {len(shards)} of {want} shards; rerun to finish")
    boards: list[dict[str, Any]] = []
    for p in shards:
        boards += list(_read(p))
    if [b["i"] for b in boards] != list(range(fp["n"])):
        raise ValueError(f"{out}: board numbers are not 0..{fp['n'] - 1}")
    return meta, boards


def _read(p: Path) -> Iterator[dict[str, Any]]:
    with p.open(encoding="utf-8") as fh:
        for line in fh:
            yield json.loads(line)
