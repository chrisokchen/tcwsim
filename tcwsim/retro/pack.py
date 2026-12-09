"""P1 player pack: answer-hidden question cards, answer sheets, and the summary that is
opened only after both players hand in their answers (plan §2, §5, §6).

Nothing a player opens first may carry scores, the other room, the field, selection
reasons, a sample auction or a preset seat; a recall card does not show the final
contract either. The coach page lists the candidates. Blank books are versioned and
never written over, so a re-run cannot erase what a player wrote.
"""

from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from tcwsim.dd.score import imps
from tcwsim.io.xls_hands import SUITS, dealer_of, vulnerability_of
from tcwsim.retro.event import Event, PairBoard
from tcwsim.retro.scoring import IMP, Scoring

SEAT_ZH = {"N": "北", "E": "東", "S": "南", "W": "西"}
SUIT_ZH = {"S": "♠", "H": "♥", "D": "♦", "C": "♣", "N": "NT"}
VUL_ZH = {"None": "雙方無身價", "NS": "南北有身價", "EW": "東西有身價", "All": "雙方有身價"}
NEXT = {"N": "E", "E": "S", "S": "W", "W": "N"}

CAT_LOSS, CAT_ASK, CAT_GOOD = "可挽回的失分", "贏分或平牌卻值得追問", "值得複製的好決定"
CATEGORIES = (CAT_LOSS, CAT_ASK, CAT_GOOD)
CAT_COACH = "教練自選"
CAPTAIN_TEAM, CAPTAIN_FIELD = 5, 2  # 預設: |IMP of the raw swing| >= 5, |own field| <= 2


@dataclass
class Candidate:
    category: str
    pb: PairBoard
    reason: str

    @property
    def rb(self) -> tuple[int, int]:
        return self.pb.line.round, self.pb.line.board


def candidates(pbs: list[PairBoard], scoring: Scoring = IMP) -> dict[str, list[Candidate]]:
    """Plan §6 with the official scores only (P1: no model, no automatic grading).
    Team gain, flat or loss follows the event's scoring, from the raw difference."""
    out: dict[str, list[Candidate]] = {c: [] for c in CATEGORIES}
    for pb in pbs:
        x, f = pb.line, pb.field_imp
        t = scoring.sign(x.team_raw)
        if x.status != "normal" or f is None or t is None:
            continue
        if f <= -5:
            out[CAT_LOSS].append(Candidate(CAT_LOSS, pb, f"本桌對場 {f:+d}"))
        if t > 0 and f <= -4:
            out[CAT_ASK].append(Candidate(
                CAT_ASK, pb, f"{scoring.team_text(x.team_raw)}、本桌對場 {f:+d}"))
        elif t == 0 and abs(f) >= 5:
            out[CAT_ASK].append(Candidate(CAT_ASK, pb, f"平牌、本桌對場 {f:+d}"))
        if f >= 4:
            out[CAT_GOOD].append(Candidate(CAT_GOOD, pb, f"本桌對場 {f:+d}"))
    out[CAT_LOSS].sort(key=lambda c: (c.pb.field_imp, c.rb))
    # opposite signs (team gain, own loss) first, then the larger own loss
    out[CAT_ASK].sort(key=lambda c: (not scoring.sign(c.pb.line.team_raw) > 0,
                                     c.pb.field_imp, c.rb))
    out[CAT_GOOD].sort(key=lambda c: (-c.pb.field_imp, c.rb))
    return out


def default_picks(cands: dict[str, list[Candidate]]) -> list[Candidate]:
    """The first candidate of each category, one board once."""
    picks: list[Candidate] = []
    for cat in CATEGORIES:
        c = next((c for c in cands[cat] if c.rb not in {p.rb for p in picks}), None)
        if c is not None:
            picks.append(c)
    return picks


Wanted = tuple[tuple[int, int], str]  # (round, board), coach's reason ("" = none)


def parse_picks(text: str) -> list[Wanted]:
    """``2-12,3-23,5-7:想看部分合約競叫`` -> [((2, 12), ""), ..., ((5, 7), "想看…")]."""
    out = []
    for part in (t.strip() for t in text.split(",")):
        if not part:
            continue
        rb, _, reason = part.partition(":")
        r, b = (int(v) for v in rb.split("-"))
        out.append(((r, b), reason.strip()))
    return out


def choose(cands: dict[str, list[Candidate]], wanted: list[Wanted],
           pbs: list[PairBoard] | None = None) -> list[Candidate]:
    """Coach's choice, meant in category order (loss, ask, good): the i-th board is
    filed under the i-th category when it is a candidate there, else under the first
    category that lists it. Any other board the pair played may be chosen with a
    reason (category 教練自選). A board may be chosen once. No choice: the default."""
    if not wanted:
        return default_picks(cands)
    out: list[Candidate] = []
    for i, (rb, reason) in enumerate(wanted):
        if rb in {c.rb for c in out}:
            raise ValueError(f"第 {rb[0]} 圈第 {rb[1]} 牌選了兩次")
        order = ([CATEGORIES[i]] if i < len(CATEGORIES) else []) + list(CATEGORIES)
        c = next((c for cat in order for c in cands[cat] if c.rb == rb), None)
        if c is not None:
            out.append(Candidate(c.category, c.pb, c.reason + (f"；教練：{reason}" if reason
                                                               else "")))
            continue
        pb = next((p for p in pbs or [] if (p.line.round, p.line.board) == rb), None)
        if pb is None or pb.result.kind not in ("played", "passed"):
            raise ValueError(f"第 {rb[0]} 圈第 {rb[1]} 牌不是你們實際上場的牌")
        if not reason:
            raise ValueError(f"第 {rb[0]} 圈第 {rb[1]} 牌不在分數候選中，"
                             "請寫成「圈-牌:理由」")
        out.append(Candidate(CAT_COACH, pb, f"教練：{reason}"))
    return out


def captain_boards(pbs: list[PairBoard], scoring: Scoring = IMP) -> list[PairBoard]:
    """Big team swings made at the teammates' table: our table near the field
    (|own field| <= 2) and the raw swing worth at least 5 IMPs (預設 thresholds)."""
    return [pb for pb in pbs
            if pb.line.status == "normal" and pb.line.team_raw is not None
            and pb.field_imp is not None and abs(pb.field_imp) <= CAPTAIN_FIELD
            and abs(imps(pb.line.team_raw)) >= CAPTAIN_TEAM]


# --- text ----------------------------------------------------------------------

def hand_text(hand: dict[str, str]) -> str:
    return " ".join(SUIT_ZH[s] + (hand[s] or "—") for s in SUITS)


def contract_text(pb: PairBoard) -> str:
    r = pb.result
    if r.kind == "passed":
        return "全 Pass"
    if r.kind != "played":
        return "（原表沒有）"
    return f"{r.level}{SUIT_ZH[r.strain]}{'X' * r.doubled}，{SEAT_ZH[r.declarer]}家主打"


def seats_of(direction: str) -> tuple[str, str]:
    return ("N", "S") if direction == "NS" else ("E", "W")


def leader_of(pb: PairBoard) -> str | None:
    r = pb.result
    return NEXT[r.declarer] if r.kind == "played" else None


def board_head(pb: PairBoard) -> str:
    b = pb.line.board
    return (f"第 {pb.line.round} 圈第 {b} 牌（{VUL_ZH[vulnerability_of(b)]}，"
            f"發牌：{SEAT_ZH[dealer_of(b)]}）")


# Answer fields are table rows, never runs of underscores: Word conversion reads
# paired underscores as bold markers and drops them. A separator line longer than 72
# characters makes pandoc give the answer column most of the page width.
AUCTION = ["| 次序 | 北 | 東 | 南 | 西 |", "| --- | --- | --- | --- | --- |",
           *(f"| {i} |  |  |  |  |" for i in range(1, 7))]
SOURCE = "叫序來源（圈一個）：原始紀錄／本人回憶。記不得的格子寫 ?；`=` 只表示還沒輪到。"
WIDE = "| " + "-" * 24 + " | " + "-" * 56 + " |"
BLANK = "|  |  |"
PAGE = "<!-- 換頁 -->"  # page break in the printed copy, invisible in Markdown
CONFIDENCE = ("把握程度（圈：高／中／低）", 0)


def answer_table(rows: list[tuple[str, int]]) -> list[str]:
    """(question, extra blank lines for handwriting)."""
    out = ["| 問題 | 回答 |", WIDE]
    for q, extra in rows:
        out.append(f"| {q} |  |")
        out += [BLANK] * extra
    return out


def _auction_part() -> list[str]:
    return ["**1. 叫序**", "", SOURCE, "", *AUCTION, "", "**2. 當時的想法**", ""]


RECALL_ROWS = [
    ("最後一個關鍵叫品", 0), ("我當時認為它的意思", 1),
    ("我認為同伴可以 Pass 嗎？（圈：可以／不可以／不確定）", 0),
    ("我考慮過的另一個選項", 0), ("沒選它的原因", 1),
    ("什麼樣的同伴牌會讓我再叫", 1),
    ("我記得的最後合約、誰主打", 0), CONFIDENCE,
]


def lead_rows(defence_tricks: int) -> list[tuple[str, int]]:
    return [("我攻的牌", 0), ("理由", 1), ("我考慮過的另一張", 0), ("沒攻它的原因", 1),
            ("我希望同伴有什麼牌", 1),
            (f"我預想的防守墩從哪裡來（打倒要 {defence_tricks} 墩）", 2), CONFIDENCE]


PARTNER_ROWS = [
    ("同伴首攻前，我希望同伴攻什麼", 0), ("為什麼", 1),
    ("第一墩我打算出哪張、表示什麼", 1),
    ("我第一次取得出牌權時，打算續攻什麼", 0), ("為什麼", 1), CONFIDENCE,
]

# card kinds (plan reply A2); "decision blind" needs a confirmed auction and waits for P4
KIND_LEAD, KIND_PARTNER, KIND_RECALL = "首攻", "防守同伴", "原牌回憶"


def card_kind(pb: PairBoard, seat: str) -> str:
    if leader_of(pb) == seat:
        return KIND_LEAD
    if pb.declared is False:
        return KIND_PARTNER
    return KIND_RECALL


def card_lines(pb: PairBoard, seat: str) -> list[str]:
    """What the player in ``seat`` could see. Defenders know the final contract and
    its declarer; a recall card (our auction, our play) leaves it out because it
    points to the level and the strain: the player writes it down at the end."""
    hand = pb.line.src.deal.hands[seat]
    kind = card_kind(pb, seat)
    lines = [f"### {board_head(pb)}", "",
             f"- 這副你坐：**{SEAT_ZH[seat]}**",
             f"- 你的牌：{hand_text(hand)}"]
    if kind == KIND_RECALL:
        return lines + ["", "請先回想叫牌。最後合約這裡不印，請寫在最後一題。", "",
                        *_auction_part(), *answer_table(RECALL_ROWS)]
    lines += [f"- 最後合約（原表）：{contract_text(pb)}", ""]
    if kind == KIND_LEAD:
        need = 8 - pb.result.level
        return lines + ["你是首攻者。", "", *_auction_part(), *answer_table(lead_rows(need))]
    return lines + ["同伴首攻。", "", *_auction_part(), *answer_table(PARTNER_ROWS)]


def player_sheet(ev: Event, name: str, rounds: dict[int, str],
                 picks: list[Candidate], extras: list[PairBoard],
                 seat_of: dict[tuple[int, str], str], version: int = 1) -> list[str]:
    """``rounds``: round -> the pair's direction (NS / EW) in that round. With every
    seat known the sheet is the whole pack for this player: one file to print."""
    known = all((r, name) in seat_of for r in rounds)
    lines = [
        f"# {ev.name}　復盤補記：{name}", "",
        f"題本 v{version}（交回時請保留這一行）", "",
        ("**先自己寫，寫完才和同伴對照。** 記不得就留空，不要猜。"
         "答完交給教練之前，不要打開「摘要」。"), "",
    ]
    if known:
        lines += ["## 一、每圈座位（已確認）", "", "| 圈 | 我坐 |", "| ---: | --- |",
                  *(f"| {r} | {SEAT_ZH[seat_of[(r, name)]]} |" for r in rounds), ""]
    else:
        lines += [("建議順序：先填「一、每圈座位」交給教練；教練依座位重新產生這份表，"
                   "題卡就會直接附上你自己的牌。"), "",
                  "## 一、每圈座位", "",
                  "| 圈 | 我坐（圈一個） |", "| ---: | --- |",
                  *(f"| {r} | {'／'.join(SEAT_ZH[x] for x in seats_of(d))} |"
                    for r, d in rounds.items()), ""]
    blocks: list[list[str]] = []
    for i, c in enumerate(picks):
        head = [f"## 二、題卡（{len(picks)} 副）", ""] if i == 0 else []
        blocks.append(head + _board_block(c.pb, name, seat_of))
    for i, pb in enumerate(extras):
        head = ["## 三、補記（不是題目，照記得的寫）", ""] if i == 0 else []
        blocks.append(head + _board_block(pb, name, seat_of))
    blocks.append(["## 四、自選一副", "",
                   "你自己在意的任何一副（小分牌、時間壓力、和同伴想法不同……）。", "",
                   *answer_table([("第幾圈第幾牌", 0), ("我坐哪一家", 0), ("為什麼想看", 1)]),
                   "", *_auction_part(), *answer_table(RECALL_ROWS), ""])
    for i, blk in enumerate(blocks):
        lines += ([PAGE, ""] if i else []) + blk
    return lines


def _board_block(pb: PairBoard, name: str, seat_of: dict[tuple[int, str], str]) -> list[str]:
    seat = seat_of.get((pb.line.round, name))
    a, b = seats_of(pb.direction)
    if seat:
        return card_lines(pb, seat) + [""]
    tag = f"R{pb.line.round}B{pb.line.board}"
    return [f"### {board_head(pb)}", "",
            (f"這圈你坐哪一家？坐{SEAT_ZH[a]}請打開 `題卡/{tag}-{a}.md`，"
             f"坐{SEAT_ZH[b]}請打開 `題卡/{tag}-{b}.md`。"
             "**只開自己那一張**，答案寫在那張卡上。"), ""]


def coach_lines(ev: Event, names: tuple[str, str], summary: list[str],
                cands: dict[str, list[Candidate]], picks: list[Candidate],
                extras: list[PairBoard], all_pbs: list[PairBoard] | None = None) -> list[str]:
    all_pbs = all_pbs or []
    lines = [f"# {ev.name}　摘要（兩人交完答案後才開）", "", "## 成績", "", *summary, "",
             "防守的副數也包含對手的叫牌和我方的競叫，不能據此就說防守是弱項。", "",
             "## 這次的題卡與選題理由", "",
             "| 類別 | 牌 | 理由 |", "| --- | --- | --- |"]
    lines += [f"| {c.category} | 第 {c.rb[0]} 圈第 {c.rb[1]} 牌 | {c.reason} |" for c in picks]
    if extras:
        lines += ["", "補記：" + "、".join(
            f"第 {p.line.round} 圈第 {p.line.board} 牌" for p in extras)]
    lines += ["", "## 其他候選（只依官方分數，P1）", ""]
    for cat in CATEGORIES:
        lines.append(f"- **{cat}**：" + ("、".join(
            f"{c.rb[0]}-{c.rb[1]}（{c.reason}）" for c in cands[cat]) or "無"))
    sc = ev.scoring
    cap = sorted(captain_boards(all_pbs, sc), key=lambda q: (q.line.round, q.line.board))
    lines += ["", "## 隊友那桌造成的大分差（不放進題卡，給隊長）", "",
              (f"本桌對場絕對值 ≤ {CAPTAIN_FIELD}、兩桌原始分差換算 ≥ {CAPTAIN_TEAM} IMP"
               "【預設門檻】。"), ""]
    if cap:
        lines += ["| 牌 | 本桌 | 另一室 | 原始分差 | 本桌對場 |",
                  "| --- | --- | --- | --- | ---: |"]
    else:
        lines.append("沒有。")
    for pb in cap:
        other = "C" if pb.room == "O" else "O"
        lines.append(f"| 第 {pb.line.round} 圈第 {pb.line.board} 牌 | "
                     f"{pb.result.text.split()[0]} | "
                     f"{(pb.line.room_result(other).text.split() or ['—'])[0]} | "
                     f"{pb.line.team_raw:+d}（{sc.team_text(pb.line.team_raw)}） | "
                     f"{pb.field_imp:+d} |")
    lines.append("")
    return lines


# --- meeting record (plan reply C3) ---------------------------------------------------

HINTS = "無／看過分數／看過題目內容（例如教練的回報）／和同伴討論過"


def meeting_lines(ev: Event, names: tuple[str, str], picks: list[Candidate],
                  extras: list[PairBoard]) -> list[str]:
    """A blank form for the coach: what the review produced and whether it lasted."""
    def table(rows: list[str]) -> list[str]:
        return ["| 項目 | 內容 |", "| --- | --- |", *(f"| {r} |  |" for r in rows), ""]

    lines = [f"# {ev.name}　會談紀錄（教練填）", "",
             "兩人都交卷之後才開會。程式只在第一次產生這份空白表，之後不會覆寫。", "",
             "## 一、交卷", "",
             f"提示程度：{HINTS}。", "",
             "| 人 | 交卷時間 | 題本版號 | 提示程度 |", "| --- | --- | --- | --- |",
             *(f"| {n} |  |  |  |" for n in names), "",
             "## 二、每一副", ""]
    boards = [(c.pb, c.category) for c in picks] + [(pb, "補記") for pb in extras]
    for pb, cat in boards:
        lines += [f"### 第 {pb.line.round} 圈第 {pb.line.board} 牌（{cat}）", "",
                  *table(["關鍵決策", *(f"{n} 的理由" for n in names), "提示程度",
                          "要保留或改變的動作", "負責人", "再測日期"])]
    lines += ["## 三、一週後再測（陌生牌）", "",
              ("由教練挑一副和原題相像、但支持張數或控制不同的牌，混在其他牌裡。"
               "不給提示，看兩人能不能說出當時定下的理由。"), "",
              *table(["再測日期", "用的牌（和原題差在哪）",
                      *(f"{n}：沒有提示時說了什麼理由" for n in names),
                      "結論：要保留的動作留下來了嗎"])]
    return lines


# --- seats --------------------------------------------------------------------------

class SeatError(ValueError):
    pass


def read_seats(path: Path, names: tuple[str, str], rounds: dict[int, str]
               ) -> dict[tuple[int, str], str]:
    """``seats.tsv``: round <TAB> name <TAB> seat (N/E/S/W), one header line. Every
    player needs a seat in every round, inside that round's direction, and the two
    players in different seats; otherwise nothing is produced (a wrong seat hands a
    player the wrong cards)."""
    errors: list[str] = []
    out: dict[tuple[int, str], str] = {}
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        parts = [p.strip() for p in line.split("\t")]
        if not line.strip() or (i == 1 and not parts[0].isdigit()):
            continue
        if len(parts) < 3 or not parts[0].isdigit():
            errors.append(f"第 {i} 行看不懂：{line!r}")
            continue
        rnd, name, seat = int(parts[0]), parts[1], parts[2].upper()
        if name not in names:
            errors.append(f"第 {i} 行：{name} 不是 --pair 的名字")
        elif rnd not in rounds:
            errors.append(f"第 {i} 行：沒有第 {rnd} 圈")
        elif seat not in seats_of(rounds[rnd]):
            errors.append(f"第 {i} 行：第 {rnd} 圈你們坐 {rounds[rnd]}，{name} 填了 {seat}")
        elif (rnd, name) in out:
            errors.append(f"第 {i} 行：{name} 第 {rnd} 圈填了兩次")
        else:
            out[(rnd, name)] = seat
    for rnd in rounds:
        for name in names:
            if (rnd, name) not in out:
                errors.append(f"缺 {name} 第 {rnd} 圈的座位")
        if all((rnd, n) in out for n in names) and out[(rnd, names[0])] == out[(rnd, names[1])]:
            errors.append(f"第 {rnd} 圈兩人都填 {out[(rnd, names[0])]}")
    if errors:
        raise SeatError("座位表有錯，沒有產檔：\n" + "\n".join(errors))
    return out


# --- versions: blank books never overwrite what a player wrote ---------------------

ANSWERS = "答卷"
BOOK = re.compile(r"題本-v(\d+)")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _versions(out: Path) -> list[tuple[int, Path]]:
    if not out.is_dir():
        return []
    found = [(int(m.group(1)), d) for d in out.iterdir()
             if d.is_dir() and (m := BOOK.fullmatch(d.name))]
    return sorted(found)


def _manifest(book: Path) -> dict[str, str]:
    p = book / "manifest.tsv"
    if not p.exists():
        return {}
    return dict(line.split("\t", 1) for line in p.read_text(encoding="utf-8").splitlines()
                if "\t" in line)


def _write_manifest(book: Path, entries: dict[str, str]) -> None:
    (book / "manifest.tsv").write_text(
        "".join(f"{k}\t{v}\n" for k, v in sorted(entries.items())), encoding="utf-8")


def rescue(out: Path, n: int, book: Path,
           seat_of: dict[tuple[int, str], str]) -> list[Path]:
    """Copy every file of blank book ``n`` that someone changed into ``答卷/``; the
    name says the book version, who wrote it (when the seat tells) and a content hash,
    so a second run copies nothing new."""
    saved = []
    for rel, h in _manifest(book).items():
        p = book / rel
        if not p.exists():
            continue
        data = p.read_bytes()
        got = _sha(data)
        if got == h:
            continue
        stem = Path(rel).stem
        m = re.fullmatch(r"R(\d+)B\d+-([NESW])", stem)
        if m:
            who = [nm for (r, nm), s in seat_of.items() if r == int(m.group(1)) and s == m.group(2)]
            stem += "-" + (who[0] if who else "填答人未知")
        dst = out / ANSWERS / f"{stem}-v{n}-{got[:8]}{p.suffix}"
        if not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dst)
            saved.append(dst)
    return saved


RAW_BREAK = '```{=openxml}\n<w:p><w:r><w:br w:type="page"/></w:r></w:p>\n```'


def to_docx(md: Path) -> Path | None:
    """Printable Word copy, one board a page; None when pandoc is not installed."""
    exe = shutil.which("pandoc")
    if exe is None:
        return None
    dst = md.with_suffix(".docx")
    text = md.read_text(encoding="utf-8").replace(PAGE, RAW_BREAK)
    subprocess.run([exe, "-f", "markdown-smart", "-o", str(dst)], input=text.encode("utf-8"),
                   check=True)
    return dst


def write_pack(ev: Event, names: tuple[str, str], pbs: list[PairBoard], summary: list[str],
               picks: list[Candidate], extras: list[PairBoard], out: Path,
               seat_of: dict[tuple[int, str], str] | None = None,
               docx: bool = False) -> list[Path]:
    """Blank books go to ``out/題本-v<n>/`` with a manifest of hashes. A book is never
    written over: files a player changed are first copied to ``out/答卷/``; a run that
    would produce the same book reuses it, any change makes version n+1. Separate
    question cards are written only for boards where some player's seat is unknown.
    The coach's summary stays outside the books."""
    seat_of = seat_of or {}
    out.mkdir(parents=True, exist_ok=True)
    rounds = {pb.line.round: pb.direction for pb in sorted(pbs, key=lambda q: q.line.round)}
    versions = _versions(out)
    saved = rescue(out, *versions[-1], seat_of) if versions else []

    def render(n: int) -> dict[str, str]:
        texts = {}
        for pb in [c.pb for c in picks] + extras:
            if all((pb.line.round, nm) in seat_of for nm in names):
                continue
            for seat in seats_of(pb.direction):
                rel = f"題卡/R{pb.line.round}B{pb.line.board}-{seat}.md"
                texts[rel] = "\n".join([f"題本 v{n}", "", *card_lines(pb, seat)]) + "\n"
        for nm in names:
            texts[f"補記-{nm}.md"] = "\n".join(
                player_sheet(ev, nm, rounds, picks, extras, seat_of, n)) + "\n"
        return texts

    n = versions[-1][0] if versions else 1
    texts = render(n)
    hashes = {rel: _sha(t.encode("utf-8")) for rel, t in texts.items()}
    book = out / f"題本-v{n}"
    old = _manifest(book) if versions else {}
    if not versions or {k: v for k, v in old.items() if k.endswith(".md")} != hashes:
        if versions:
            n += 1
            texts = render(n)
            hashes = {rel: _sha(t.encode("utf-8")) for rel, t in texts.items()}
            book = out / f"題本-v{n}"
        book.mkdir(parents=True)
        for rel, t in texts.items():
            p = book / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(t.encode("utf-8"))
        old = dict(hashes)
    if docx:
        for nm in names:
            md = book / f"補記-{nm}.md"
            rel = md.with_suffix(".docx").name
            if rel in old:
                continue  # never overwrite a printed (maybe typed-in) copy
            d = to_docx(md)
            if d is not None:
                old[rel] = _sha(d.read_bytes())
    _write_manifest(book, old)
    meeting = out / "會談紀錄.md"
    if not meeting.exists():  # the coach writes in it: never overwritten
        meeting.write_text("\n".join(meeting_lines(ev, names, picks, extras)) + "\n",
                           encoding="utf-8")
    p = out / "摘要-交答案後才開.md"
    cands = candidates(pbs, ev.scoring)
    p.write_text("\n".join(coach_lines(ev, names, summary, cands, picks, extras, pbs)) + "\n",
                 encoding="utf-8")
    return saved + [book / rel for rel in sorted(old)] + [meeting, p]
