"""Per-board result records for experiments (plan R1-1, PRD CMN-07/09, RPT-02).

One experiment writes JSON Lines of these records. Everything is kept per
vulnerability: a board may have three scorable vulnerabilities and one table that
could not be scored, and averaging the remaining three would silently change the
question (the four vulnerabilities are weighted equally, decided 2026-12-02).

Identity: ``board_id`` is for people; ``fingerprint`` (a hash of the cards) decides
whether two records are the same deal. A table run is identified by experiment
version + batch + arm + layer + style + vulnerability + fingerprint.
"""

from __future__ import annotations

import gzip
import hashlib
import json
from collections.abc import Iterable, Iterator
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

SCHEMA = 1
VULS = ("none", "NS", "EW", "both")
IMP_CAP = 24

# table states
DONE = "done"                  # auction finished by the system's own rules
FALLBACK_DONE = "fallback"     # finished, but a versioned fallback rule chose a call
UNSCORABLE = "unscorable"      # no score: see reason
STATES = (DONE, FALLBACK_DONE, UNSCORABLE)

# reasons for UNSCORABLE
NO_RULE = "no_rule"                    # no call available where one is required
ILLEGAL = "illegal"                    # the rules asked for an illegal call
FORCING_UNRESOLVED = "forcing"         # auction ended while a force was pending
UNSUPPORTED = "unsupported"            # a higher-priority rule has a condition we cannot run
CALL_LIMIT = "call_limit"              # the auction did not end within the call limit
MISSING_DD = "missing_dd"              # the double-dummy cell for the contract is not stored
REASONS = (NO_RULE, ILLEGAL, FORCING_UNRESOLVED, UNSUPPORTED, CALL_LIMIT, MISSING_DD)


def fingerprint(pbn: str) -> str:
    """Hash of the cards, independent of which seat the PBN string starts with."""
    first, rest = pbn.split(":")
    hands = rest.split()
    i0 = "NESW".index(first)
    by_seat = {"NESW"[(i0 + k) % 4]: h for k, h in enumerate(hands)}
    canon = " ".join(by_seat[s] for s in "NESW")
    return hashlib.sha1(canon.encode("ascii")).hexdigest()[:16]


@dataclass
class CallTrace:
    seat: str
    call: str                      # the call actually made
    intent: str = ""               # what the rules asked for (differs when illegal)
    legal: bool = True
    disposition: str = "made"      # made | coerced_pass (legacy mode) | stopped
    layer: str = "node"            # node | state | fallback | opponent | forced | prefix
    rule_id: str = ""              # bbDsl path such as "1H/3C/4H", or opponent rule name
    status: str = ""               # 原 確 定 補 讀 預 (empty when not from a definition)
    meaning: str = ""              # public meaning shown to the other side
    forcing_before: str = ""
    forcing_after: str = ""


@dataclass
class TableRun:
    experiment: str
    batch: str
    arm: str                       # baseline or candidate name
    layer: str
    style: str
    vul: str
    fingerprint: str
    board_id: str
    calls: list[str]
    state: str
    reason: str = ""
    contract: str = ""             # e.g. "4H" / "3NX"; "" when passed out or unscorable
    declarer: str = ""
    doubled: int = 0
    tricks: int | None = None
    ns_score: int | None = None
    mode: str = "strict"           # strict | legacy
    trace: list[CallTrace] = field(default_factory=list)
    schema: int = SCHEMA

    @property
    def key(self) -> str:
        return (f"{self.experiment}/{self.batch}/{self.arm}/{self.layer}/{self.style}/"
                f"{self.vul}/{self.fingerprint}")

    @property
    def scorable(self) -> bool:
        return self.state != UNSCORABLE and self.ns_score is not None


@dataclass
class PairCell:
    """One vulnerability of one board: candidate table against baseline table."""
    vul: str
    base_key: str
    cand_key: str
    base_state: str
    cand_state: str
    reason: str = ""               # why d is missing
    d: int | None = None           # IMP(candidate NS score - baseline NS score)
    first_diff: int | None = None  # index of the first call (or meaning) that differs


@dataclass
class PairBoard:
    fingerprint: str
    board_id: str
    cand: str
    base: str
    layer: str
    style: str
    cells: list[PairCell]
    tags: dict[str, Any] = field(default_factory=dict)
    schema: int = SCHEMA

    @property
    def complete(self) -> bool:
        return len(self.cells) == len(VULS) and all(c.d is not None for c in self.cells)

    @property
    def d_mean(self) -> float | None:
        """Equal-weight mean over the four vulnerabilities; None unless all four are known."""
        if not self.complete:
            return None
        return sum(c.d for c in self.cells) / len(VULS)  # type: ignore[misc]

    def bounds(self, cap: int = IMP_CAP) -> tuple[float, float]:
        """Range of the board mean when unknown cells may be anything in [-cap, cap]."""
        known = [c.d for c in self.cells if c.d is not None]
        unknown = len(VULS) - len(known)
        s = sum(known)
        return ((s - cap * unknown) / len(VULS), (s + cap * unknown) / len(VULS))

    @property
    def first_diff(self) -> int | None:
        idx = [c.first_diff for c in self.cells if c.first_diff is not None]
        return min(idx) if idx else None


# ----------------------------------------------------------------------------- io
def _open(path: Path, mode: str):
    if str(path).endswith(".gz"):
        return gzip.open(path, mode + "t", encoding="utf-8", newline="\n")
    return open(path, mode, encoding="utf-8", newline="\n")


def to_json(rec: Any) -> dict[str, Any]:
    d = asdict(rec)
    d["_type"] = type(rec).__name__
    return d


def from_json(d: dict[str, Any]) -> Any:
    d = dict(d)
    kind = d.pop("_type")
    if kind == "TableRun":
        d["trace"] = [CallTrace(**t) for t in d.get("trace", [])]
        return TableRun(**d)
    if kind == "PairBoard":
        d["cells"] = [PairCell(**c) for c in d["cells"]]
        return PairBoard(**d)
    if kind == "CallTrace":
        return CallTrace(**d)
    raise ValueError(f"unknown record type {kind!r}")


def write_jsonl(path: str | Path, records: Iterable[Any], append: bool = False) -> int:
    n = 0
    with _open(Path(path), "a" if append else "w") as f:
        for r in records:
            f.write(json.dumps(to_json(r), ensure_ascii=False) + "\n")
            n += 1
    return n


def read_jsonl(path: str | Path) -> Iterator[Any]:
    with _open(Path(path), "r") as f:
        for line in f:
            if line.strip():
                yield from_json(json.loads(line))
