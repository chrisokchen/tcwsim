"""Gap list per situation class (plan R3-7; PRD SYS-07, R3 precondition).

The R3 comparison is only readable after the user has reviewed, for each system,
the gaps of the classes being compared. This module lists them with the same
criteria for every system, so the review is the same for all three (SYS-07).

A class is a set of regular expressions on the definition path ("1C/1D/2NT"):
a table belongs to the first class whose pattern matches the deepest call the
side took from the definition. When the responder had already passed (third or
fourth seat openings) the path is prefixed "P " ("P 1H/2C" is Drury, not a 2/1):
those calls come from the definition's ``actions`` overrides, which in these
files are the passed-hand trees. Classes are given per system because the same
hands take different paths (a 20-point balanced hand is 2NT in one system and
1♣ then 2NT in another).

Gaps, each counted on the run and grouped by the definition call where it shows:

- 欠叫沒寫: someone owed a call and the definition had none (the fallback bid);
- 局下停叫: the side stopped below game where the definition says nothing, with
  25+ combined HCP and a double-dummy game;
- 局停漏滿貫: the side stopped in game with 33+ combined HCP and a DD slam;
- 常打不成: a final definition call whose contracts go down at least half the time;
- 經過【預】: a working default was used;
- 條件沒執行: a condition the simulator could not check (e.g. suit quality).

And from the definition itself: nodes per status, invitations and forcing calls
with nothing below them, and calls never reached on the run.
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from tcwsim.audit import core
from tcwsim.engine.hand import parse_deal
from tcwsim.match.analysis import GAME, seats_of

NOTHING_BELOW = {"one_round": "F1", "game": "GF", "slam": "SL"}
GAME_HCP = 25
SLAM_HCP = 33
DOWN_SHARE = 0.5
DOWN_MIN = 30
KINDS = ("欠叫沒寫", "局下停叫", "局停漏滿貫", "常打不成", "經過【預】", "條件沒執行")
WHY = {
    "欠叫沒寫": "有人欠叫，定義檔沒有叫品，由共用收尾補叫",
    "局下停叫": f"定義檔沒寫而停在局下，聯手 {GAME_HCP}+ 點、雙明手有局",
    "局停漏滿貫": f"停在成局，聯手 {SLAM_HCP}+ 點、雙明手有滿貫",
    "常打不成": f"最後一個定義檔叫品之後，合約打不成至少 {DOWN_SHARE:.0%}（至少 {DOWN_MIN} 桌）",
    "經過【預】": "叫品是工作預設（status 含「預」）",
    "條件沒執行": "這個叫品有條件模擬器檢查不了（如套質、文字說明）",
}


def load_classes(path: str | Path) -> dict[str, dict[str, list[re.Pattern]]]:
    """JSON: {system: {class: [regex, ...]}}; class order is kept (first match wins)."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return {s: {c: [re.compile(x) for x in xs] for c, xs in cl.items()} for s, cl in raw.items()}


def classify(path: str, classes: dict[str, list[re.Pattern]]) -> str | None:
    for name, pats in classes.items():
        if any(p.search(path) for p in pats):
            return name
    return None


PASSED = "P "


def responder_passed(calls: str, dealer: str) -> bool:
    """The side opened in third or fourth position, after its responder passed
    (the engine's ``responder_passed``: first side call at index 2 or later)."""
    seats = seats_of(dealer, 99)
    at = next((i for i, (c, s) in enumerate(zip(calls.split(), seats)) if c != "P" and s in "NS"),
              None)
    return at is not None and at >= 2


def side_path(t: dict) -> str:
    """Deepest call the side took from the definition ("" if none)."""
    return next((r for r, lay in zip(reversed(t["rules"]), reversed(t["layers"])) if lay == "n"),
                "")


def ns_hcp(pbn: str) -> int:
    h = parse_deal(pbn)
    return h["N"].hcp + h["S"].hcp


def game_available(dd: dict) -> bool:
    return any(dd[s][x] >= GAME[x] + 6 for s in "NS" for x in "CDHSN")


def slam_available(dd: dict) -> bool:
    return any(dd[s][x] >= 12 for s in "NS" for x in "CDHSN")


def _is_game(c: list | None) -> bool:
    return c is not None and c[0] < 6 and c[0] >= GAME[c[1]]


@dataclass
class Item:
    kind: str
    path: str
    n: int = 0
    example: int = -1
    extra: str = ""


@dataclass
class ClassGaps:
    tables: int = 0
    clean_two: int = 0                  # no fallback in the first four side calls
    items: dict[tuple[str, str], Item] = field(default_factory=dict)
    ends: dict[str, list[int]] = field(default_factory=lambda: defaultdict(lambda: [0, 0, -1]))

    def hit(self, kind: str, path: str, board: int, extra: str = "") -> None:
        it = self.items.setdefault((kind, path), Item(kind, path, extra=extra))
        it.n += 1
        if it.example < 0:
            it.example = board

    def total(self, kind: str) -> int:
        return sum(i.n for i in self.items.values() if i.kind == kind)

    def by_kind(self, kind: str) -> list[Item]:
        return sorted((i for i in self.items.values() if i.kind == kind), key=lambda i: -i.n)


def scan_run(boards: list[dict[str, Any]], system: str,
             classes: dict[str, list[re.Pattern]]) -> tuple[dict[str, ClassGaps], set[str]]:
    """Gaps per class of one system, and every definition path reached on the run."""
    out: dict[str, ClassGaps] = defaultdict(ClassGaps)
    reached: set[str] = set()
    for bd in boards:
        t = bd["t"][system]
        pre = PASSED if responder_passed(t["calls"], bd["dealer"]) else ""
        reached.update(pre + r for r, lay in zip(t["rules"], t["layers"]) if lay == "n")
        deep = pre + side_path(t) if side_path(t) else ""
        cls = classify(deep, classes) if deep else None
        if cls is None:
            continue
        g = out[cls]
        g.tables += 1
        i, lay, rules, c = bd["i"], t["layers"], t["rules"], t["contract"]
        side = [x for x, seat in zip(t["calls"].split(), seats_of(bd["dealer"], 99)) if seat in "NS"]
        k = next((j for j, x in enumerate(side) if x != "P"), 0)
        g.clean_two += "f" not in lay[k:k + 4]
        last_n, owed = "", False
        for r, code, st in zip(rules, lay, t["status"]):
            if code == "n":
                last_n = pre + r
                if "預" in st:
                    g.hit("經過【預】", pre + r, i)
            elif code == "f" and last_n and not owed:     # the first owed call only
                g.hit("欠叫沒寫", last_n, i)
                owed = True
        for sk in t["skipped"]:
            p, _, what = str(sk).partition(":")
            g.hit("條件沒執行", pre + p, i, what)
        if t["score"] is None:
            continue
        stopped = lay.endswith("p")
        hcp = ns_hcp(bd["pbn"])
        if stopped and not _is_game(c) and (c is None or c[0] < 6) and hcp >= GAME_HCP \
                and game_available(bd["dd"]):
            g.hit("局下停叫", deep, i)
        if stopped and _is_game(c) and hcp >= SLAM_HCP and slam_available(bd["dd"]):
            g.hit("局停漏滿貫", deep, i)
        if c is not None:
            e = g.ends[deep]
            e[0] += 1
            e[1] += bd["dd"][c[3]][c[1]] < c[0] + 6
            if e[2] < 0:
                e[2] = i
    for g in out.values():
        for p, (n, down, ex) in g.ends.items():
            if n >= DOWN_MIN and down / n >= DOWN_SHARE:
                g.items[("常打不成", p)] = Item("常打不成", p, n, ex, f"{down / n:.0%} 打不成")
    return out, reached


@dataclass
class Static:
    nodes: int = 0
    status: Counter = field(default_factory=Counter)
    dead_invites: list[str] = field(default_factory=list)
    dead_forcing: list[str] = field(default_factory=list)
    never: int = 0


def walk_keys(doc: Any) -> Iterator[tuple[str, tuple[str, ...], Any]]:
    """(key, path, node) for the opening tree and, prefixed "P ", for the subtrees
    in ``actions`` overrides (the passed-hand trees)."""
    from bbdsl.models.bid import BidNode

    def rec(nodes: list[Any], path: tuple[str, ...]) -> Iterator[tuple[str, tuple, Any]]:
        for n in nodes or []:
            if getattr(n, "bid", None):
                p = path + (n.bid,)
                yield PASSED + "/".join(p), p, n
                yield from rec((n.responses or []) + (n.continuations or []), p)

    for p, n in core.walk(doc):
        yield "/".join(p), p, n
        for o in getattr(n, "context_overrides", None) or []:
            if isinstance(o, dict) and o.get("actions"):
                yield from rec([BidNode.model_validate(a) for a in o["actions"]], p)


def lookup(infos: dict[str, core.NodeInfo], key: str) -> core.NodeInfo | None:
    """A passed-hand call not overridden is the opening tree's call."""
    return infos.get(key) or infos.get(key.removeprefix(PASSED))


def scan_definition(doc: Any, classes: dict[str, list[re.Pattern]], reached: set[str]
                    ) -> tuple[dict[str, Static], dict[str, core.NodeInfo]]:
    out: dict[str, Static] = defaultdict(Static)
    infos: dict[str, core.NodeInfo] = {}
    for path, p, n in walk_keys(doc):
        info = core.node_info(n, p)
        infos[path] = info
        cls = classify(path, classes)
        if cls is None:
            continue
        s = out[cls]
        s.nodes += 1
        s.status[info.status] += 1
        leaf = not (n.responses or n.continuations)
        if leaf and info.forcing == "invitational":
            s.dead_invites.append(path)
        if leaf and info.forcing in NOTHING_BELOW:
            s.dead_forcing.append(path)
        s.never += path not in reached and PASSED + path not in reached
    return out, infos


def _call(path: str) -> str:
    sym = {"S": "♠", "H": "♥", "D": "♦", "C": "♣", "N": "NT"}
    head = "（已 Pass）" if path.startswith(PASSED) else ""
    return head + "–".join(c[0] + sym[c[1]] if c[0].isdigit() else c
                           for c in path.removeprefix(PASSED).split("/"))


def render(run_dir: str | Path, boards: list[dict[str, Any]], docs: dict[str, Any],
           classes: dict[str, dict[str, list[re.Pattern]]], top: int = 10
           ) -> tuple[str, dict[str, list[list[str]]]]:
    """Markdown gap list and, per system, review rows (TSV) for every gap item."""
    run = {s: scan_run(boards, s, classes[s]) for s in classes}
    stat = {s: scan_definition(docs[s], classes[s], run[s][1]) for s in classes}
    n = len(boards)
    L = ["# 三類局面的缺口清單（R3-7）", "",
         (f"牌：`{Path(run_dir).as_posix()}` 的 {n:,} 副；三套制度用同一組標準（SYS-07）。"
          "局面依「本方從定義檔叫到的最深叫序」分類，規則見各制度的分類設定。"), "",
         "## 總表", "",
         ("| 制度 | 局面 | 桌數 | 前兩輪沒用到收尾 | 欠叫沒寫 | 局下停叫 | 局停漏滿貫 | 經過【預】 "
          "| 叫品數 | 原／補／預／其他 | 邀請後沒續叫 | 迫叫後沒續叫 | 從沒走到 |"),
         "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: |"]
    for s, cls in classes.items():
        g_all, _ = run[s]
        st_all, _ = stat[s]
        for c in cls:
            g, st = g_all.get(c, ClassGaps()), st_all.get(c, Static())
            tb = max(g.tables, 1)
            cnt = g.total
            other = st.nodes - st.status["原"] - st.status["補"] - st.status["預"]
            L.append(f"| {s} | {c} | {g.tables:,} | {g.clean_two / tb:.1%} "
                     f"| {cnt('欠叫沒寫') / tb:.1%} | {cnt('局下停叫') / tb:.1%} "
                     f"| {cnt('局停漏滿貫') / tb:.1%} | {cnt('經過【預】'):,} 叫 "
                     f"| {st.nodes:,} | {st.status['原']}／{st.status['補']}／{st.status['預']}／{other} "
                     f"| {len(st.dead_invites)} | {len(st.dead_forcing)} | {st.never:,} |")
    L += ["", ("百分比以該局面的桌數為分母；「經過【預】」數的是叫品次數。"
               "「其他」是原、補、預以外的 status（含組合如「原補」與未標）。"), ""]
    L += ["## 缺口的定義", ""] + [f"- **{k}**：{v}" for k, v in WHY.items()] + [""]

    rows: dict[str, list[list[str]]] = {}
    for s, cls in classes.items():
        g_all, _ = run[s]
        st_all, infos = stat[s]
        rows[s] = []
        L += [f"## {s}", ""]
        for c in cls:
            g, st = g_all.get(c, ClassGaps()), st_all.get(c, Static())
            L += [f"### {s}：{c}（{g.tables:,} 桌）", ""]
            for kind in KINDS:
                items = g.by_kind(kind)
                for it in items:
                    info = lookup(infos, it.path)
                    rows[s].append([s, c, kind, _call(it.path), str(it.n), str(it.example),
                                    info.status if info else "", it.extra,
                                    (info.desc if info else "")[:80], "", ""])
                if not items:
                    continue
                L += [f"**{kind}**（{len(items)} 處，共 {sum(i.n for i in items):,} 次；列前 {top}）", "",
                      "| 叫序 | 次數 | 例（牌號） | status | 附記 | 意思 |", "| --- | ---: | ---: | --- | --- | --- |"]
                for it in items[:top]:
                    info = lookup(infos, it.path)
                    L.append(f"| {_call(it.path)} | {it.n:,} | {it.example} | "
                             f"{info.status if info else ''} | {it.extra} | "
                             f"{(info.desc if info else '')[:40]} |")
                L.append("")
            for title, lst in (("邀請之後沒有任何續叫", st.dead_invites),
                               ("迫叫之後沒有任何續叫", st.dead_forcing)):
                if lst:
                    L += [f"**{title}**（{len(lst)} 個）：" + "、".join(_call(p) for p in lst[:top])
                          + ("……" if len(lst) > top else ""), ""]
                for p in lst:
                    info = infos[p]
                    rows[s].append([s, c, title, _call(p), "", "", info.status, "", info.desc[:80], "", ""])
    L += [(f"重演一副：`tcwsim match {Path(run_dir).as_posix()} --show <牌號>`。"
           "逐項審查表（TSV，最後兩欄留給審查者填「真缺口／設計如此／待判」與備註）另存。"), ""]
    return "\n".join(L) + "\n", rows


TSV_HEAD = ["制度", "局面", "缺口", "叫序", "次數", "例牌號", "status", "附記", "意思", "判斷", "備註"]
