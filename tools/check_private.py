"""Check that a commit carries no private material (plan R1-13, PRD NFR-06).

The repository is public. System definitions, research data, reports and review
records live under ccwLog/ (and runs/, data/, refs/), which are git-ignored; a
forced add or a copy into another folder would still publish them. This check
looks at what is about to be committed, not at where data is stored.

Rules
  block  a path under ccwLog/ runs/ data/ refs/
  block  a *.bbdsl.yaml (or any file under tests/fixtures/) not listed in
         tests/fixtures/ALLOWED, the list of reviewed synthetic files
  hint   content mentioning status markers, TCW build switches or private paths;
         shown for a human to look at, never a failure on its own (generic code and
         docs legitimately explain these words)

Usage
  python tools/check_private.py            # staged files (git diff --cached)
  python tools/check_private.py --tracked  # every tracked file
  python tools/check_private.py --all      # tracked and untracked (not ignored)
Exit status 1 when anything is blocked.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PRIVATE_DIRS = ("ccwLog/", "runs/", "data/", "refs/")
FIXTURES = "tests/fixtures/"
ALLOWED_FILE = ROOT / FIXTURES / "ALLOWED"
HINTS = {
    "status marker": re.compile(r"【[預補讀定確原]】|\bstatus:\s*[預補讀]"),
    "TCW build switch": re.compile(r"TCW_(1M4M|ACCEPT|OUT)\b"),
    "private path": re.compile(r"[A-Za-z]:[\\/](myCode|0memo)|0notes|1201def-|1203def-"),
}
TEXT_SUFFIXES = {".py", ".md", ".txt", ".yaml", ".yml", ".toml", ".json", ".tsv", ".csv",
                 ".cfg", ".ini", ""}


@dataclass
class Result:
    blocked: list[tuple[str, str]] = field(default_factory=list)
    hints: list[tuple[str, str]] = field(default_factory=list)


def allowed_fixtures(path: Path = ALLOWED_FILE) -> set[str]:
    if not path.exists():
        return set()
    out = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            out.add(line)
    return out


def check(paths: Iterable[str], read: Callable[[str], str | None],
          allowed: set[str]) -> Result:
    res = Result()
    for p in paths:
        p = p.replace("\\", "/")
        if p.startswith(PRIVATE_DIRS):
            res.blocked.append((p, "private folder"))
            continue
        if p.startswith(FIXTURES) and p != FIXTURES + "ALLOWED":
            if p not in allowed:
                res.blocked.append((p, "fixture not listed in tests/fixtures/ALLOWED"))
                continue
        elif p.endswith(".bbdsl.yaml"):
            res.blocked.append((p, "system definition outside tests/fixtures/"))
            continue
        if Path(p).suffix.lower() not in TEXT_SUFFIXES:
            continue
        text = read(p)
        if not text:
            continue
        for name, rx in HINTS.items():
            m = rx.search(text)
            if m:
                line = text.count("\n", 0, m.start()) + 1
                res.hints.append((p, f"{name} at line {line}: {m.group(0)!r}"))
    return res


def _git(*args: str) -> list[str]:
    out = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True,
                         encoding="utf-8", check=True).stdout
    return [x for x in out.splitlines() if x]


def _read_staged(p: str) -> str | None:
    r = subprocess.run(["git", "show", f":{p}"], cwd=ROOT, capture_output=True, check=False)
    if r.returncode != 0:
        return None
    return r.stdout.decode("utf-8", errors="replace")


def _read_worktree(p: str) -> str | None:
    f = ROOT / p
    try:
        return f.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--tracked", action="store_true", help="check every tracked file")
    ap.add_argument("--all", action="store_true",
                    help="check tracked and untracked files that git does not ignore")
    a = ap.parse_args(argv)
    if a.all:
        paths = _git("ls-files") + _git("ls-files", "--others", "--exclude-standard")
        read = _read_worktree
    elif a.tracked:
        paths, read = _git("ls-files"), _read_worktree
    else:
        paths, read = _git("diff", "--cached", "--name-only", "--diff-filter=ACMR"), _read_staged
    res = check(paths, read, allowed_fixtures())
    print(f"checked {len(paths)} file(s)")
    for p, why in res.blocked:
        print(f"BLOCK  {p}: {why}")
    for p, why in res.hints:
        print(f"hint   {p}: {why}")
    if res.blocked:
        print("private material would be committed; unstage it (git restore --staged <file>)")
        return 1
    print("ok" + (" (look at the hints above)" if res.hints else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
