"""Board pools with a double-dummy cache and resume (plan R1-7, CMN-06, NFR-04).

A pool is a folder:
  pool.json        the dealing condition (seed, batch, deals, support, styles,
                   definition hashes, opponent-rule version, sampler version) and
                   its hash. A folder built under another condition is refused,
                   with the fields that differ, never silently reused.
  batches/NNNNN.jsonl   the opportunities of one batch (freq.Row, no tables)
  done.txt         batches finished and registered, one number per line

Each batch is written to a temporary file, renamed, then registered. On resume a
registered batch is kept; anything else (a temporary file from a crash mid-write, a
renamed file not yet registered) is reported and dealt again. Dealing is
deterministic, so the result equals an uninterrupted run.

Double-dummy tables live in a separate append-only cache keyed by deal fingerprint
and endplay version, shared by every pool: changing the opponent rules rebuilds the
lists but solves nothing again. A table records which cells it has; a partial table
(e.g. imported from 12/04) is solved again in full before use. A torn last line from
an interrupted append is ignored and reported.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from importlib import metadata
from pathlib import Path

import numpy as np

from tcwsim.deal.dealer import make_batch
from tcwsim.experiment import freq as F
from tcwsim.report.records import fingerprint

SAMPLER = "freq.scan-v1"
SEATS, STRAINS = "NESW", "CDHSN"
Solver = Callable[[list[str]], list[dict]]


class PoolMismatch(RuntimeError):
    pass


def endplay_version() -> str:
    try:
        return metadata.version("endplay")
    except metadata.PackageNotFoundError:
        return "none"


def _hash(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False)
                          .encode("utf-8")).hexdigest()[:16]


def complete(table: dict | None) -> bool:
    return bool(table) and all(s in table and all(x in table[s] for x in STRAINS)
                               for s in SEATS)


# ------------------------------------------------------------------ DD cache
@dataclass
class DDCache:
    path: Path
    version: str = field(default_factory=endplay_version)
    tables: dict[str, dict] = field(default_factory=dict)
    sources: dict[str, str] = field(default_factory=dict)
    torn: int = 0
    solved: int = 0

    @classmethod
    def open(cls, folder: Path, version: str | None = None) -> DDCache:
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        v = version or endplay_version()
        c = cls(folder / f"dd-endplay-{v}.jsonl", v)
        if c.path.exists():
            with c.path.open("r", encoding="utf-8") as fh:
                for line in fh:
                    try:
                        rec = json.loads(line)
                    except json.JSONDecodeError:
                        c.torn += 1          # an interrupted append; the deal is solved again
                        continue
                    old = c.tables.get(rec["fp"], {})
                    merged = {s: {**old.get(s, {}), **rec["dd"].get(s, {})} for s in SEATS}
                    c.tables[rec["fp"]] = merged
                    c.sources[rec["fp"]] = rec.get("source", "")
        return c

    def get(self, pbn: str) -> dict | None:
        t = self.tables.get(fingerprint(pbn))
        return t if complete(t) else None

    def put(self, pbn: str, table: dict, source: str) -> None:
        fp = fingerprint(pbn)
        rec = {"fp": fp, "dd": table, "source": source, "endplay": self.version}
        with self.path.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        old = self.tables.get(fp, {})
        self.tables[fp] = {s: {**old.get(s, {}), **table.get(s, {})} for s in SEATS}
        self.sources[fp] = source

    def ensure(self, pbns: Iterable[str], solver: Solver | None = None,
               source: str = "solved", chunk: int = 256) -> dict[str, dict]:
        """Tables for every deal; only deals without a complete table are solved.
        Solved in chunks, each written before the next starts: an interruption
        loses at most one chunk."""
        pbns = list(dict.fromkeys(pbns))
        need = [p for p in pbns if self.get(p) is None]
        if need and solver is None:
            from tcwsim.dd.solver import dd_tables as solver
        for i in range(0, len(need), chunk):
            part = need[i:i + chunk]
            for p, t in zip(part, solver(part), strict=True):
                self.put(p, t, source)
            self.solved += len(part)
        return {p: self.get(p) for p in pbns}

    def import_tables(self, items: Iterable[tuple[str, dict]], source: str) -> int:
        """Store known tables (complete or partial) without solving."""
        n = 0
        for pbn, t in items:
            fp = fingerprint(pbn)
            have = self.tables.get(fp, {})
            if all(have.get(s, {}).get(x) == v for s, row in t.items() for x, v in row.items()):
                continue
            self.put(pbn, t, source)
            n += 1
        return n


# ------------------------------------------------------------------ pool
@dataclass
class Condition:
    deals: int
    seed: int
    batch: int
    support: int
    styles: list[str]
    base: str                       # sha256 of the base definition
    candidates: dict[str, str]      # name -> sha256
    opponents: str                  # opponent-rule version (East's first action)
    sampler: str = SAMPLER

    def key(self) -> str:
        return _hash(asdict(self))


def _diff(a: dict, b: dict) -> list[str]:
    return [k for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k)]


@dataclass
class Pool:
    folder: Path
    cond: Condition
    notes: list[str] = field(default_factory=list)   # what resume found and did

    @property
    def batches(self) -> int:
        return -(-self.cond.deals // self.cond.batch)

    def _done(self) -> set[int]:
        f = self.folder / "done.txt"
        if not f.exists():
            return set()
        return {int(x) for x in f.read_text(encoding="utf-8").split()}

    def _batch_file(self, k: int) -> Path:
        return self.folder / "batches" / f"{k:05d}.jsonl"

    def open_or_create(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / "batches").mkdir(exist_ok=True)
        meta = self.folder / "pool.json"
        want = {"condition": asdict(self.cond), "key": self.cond.key()}
        if meta.exists():
            have = json.loads(meta.read_text(encoding="utf-8"))
            if have["key"] != want["key"]:
                fields = _diff(have["condition"], want["condition"])
                raise PoolMismatch(f"{self.folder} 是用別的條件建的（不同：{', '.join(fields)}）；"
                                   "不沿用舊清單。換一個資料夾，或確認後刪掉它")
        else:
            meta.write_text(json.dumps(want, ensure_ascii=False, indent=1) + "\n",
                            encoding="utf-8")

    def build(self, base, cands, rules=None, hook: Callable[[str, int], None] | None = None
              ) -> None:
        """Deal every batch not yet registered. ``hook(stage, k)`` is for tests that
        simulate a crash ("written" = after the temporary file, "renamed")."""
        self.open_or_create()
        done = self._done()
        for tmp in sorted((self.folder / "batches").glob("*.tmp")):
            self.notes.append(f"刪除寫到一半的暫存檔 {tmp.name}")
            tmp.unlink()
        rng = np.random.default_rng(self.cond.seed)
        styles = tuple(self.cond.styles)
        for k in range(self.batches):
            size = min(self.cond.batch, self.cond.deals - k * self.cond.batch)
            b = make_batch(rng, size)          # always dealt, to keep the random stream
            if k in done:
                continue
            f = self._batch_file(k)
            if f.exists():
                self.notes.append(f"批次 {k} 有檔但未登記，重發")
            rows = F.scan(b, k * self.cond.batch, base, cands, support=self.cond.support,
                          styles=styles, rules=rules)
            tmp = f.with_suffix(".tmp")
            with tmp.open("w", encoding="utf-8", newline="\n") as fh:
                for r in rows:
                    fh.write(json.dumps(asdict(r), ensure_ascii=False) + "\n")
                fh.flush()
                os.fsync(fh.fileno())
            if hook:
                hook("written", k)
            os.replace(tmp, f)
            if hook:
                hook("renamed", k)
            with (self.folder / "done.txt").open("a", encoding="utf-8", newline="\n") as fh:
                fh.write(f"{k}\n")

    def rows(self) -> list[F.Row]:
        done = self._done()
        if done != set(range(self.batches)):
            raise PoolMismatch(f"牌池未完成：{len(done)}/{self.batches} 批")
        out = []
        for k in range(self.batches):
            with self._batch_file(k).open(encoding="utf-8") as fh:
                out += [F.Row(**json.loads(line)) for line in fh]
        return out

    def result(self) -> F.FreqResult:
        """The frequency counts of this pool (same as freq.count on the same condition)."""
        c = self.cond
        r = F.FreqResult.new(c.deals, c.seed, c.batch, c.support, c.styles, c.candidates)
        for row in self.rows():
            r.add(row)
        return r


def sha256_file(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def historical_rows(path: Path) -> tuple[list[dict], dict]:
    """Rows of a 12/03 pool file and its source record (for replays)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    src = {"kind": "historical", "path": str(path), "sha256": sha256_file(path),
           "seed": data.get("seed"), "deals": data.get("deals")}
    return data["rows"], src
