"""P1 player pack: nothing a player opens first may give the answer away, and a re-run
never erases what a player wrote (synthetic)."""

from __future__ import annotations

import re
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from tcwsim.retro.contract import parse_result
from tcwsim.retro.event import load_event, pair_boards
from tcwsim.retro.export import pair_rows, summary
from tcwsim.retro.pack import (
    CAT_ASK,
    CAT_COACH,
    CAT_GOOD,
    CAT_LOSS,
    KIND_LEAD,
    KIND_PARTNER,
    KIND_RECALL,
    Candidate,
    SeatError,
    candidates,
    captain_boards,
    card_kind,
    card_lines,
    choose,
    coach_lines,
    contract_text,
    default_picks,
    hand_text,
    parse_picks,
    read_seats,
    write_pack,
)
from tests.unit.test_retro_import import build

NAMES = ("甲一", "甲二")


def _event(tmp_path):
    ev = load_event(build(tmp_path))
    return ev, pair_boards(ev, NAMES)


def _pack(tmp_path, seat_of=None, docx=False, ev_pbs=None):
    ev, pbs = ev_pbs or _event(tmp_path)
    rows = pair_rows(ev, pbs)
    picks = [Candidate(CAT_LOSS, pbs[0], "理由甲"), Candidate(CAT_GOOD, pbs[1], "理由乙")]
    files = write_pack(ev, NAMES, pbs, summary(ev, NAMES, rows), picks, [], tmp_path / "pack",
                       seat_of, docx)
    return ev, pbs, files


def _all_seats(pbs):
    seat_of = {}
    for pb in pbs:
        a, b = ("N", "S") if pb.direction == "NS" else ("E", "W")
        seat_of[(pb.line.round, NAMES[0])] = b
        seat_of[(pb.line.round, NAMES[1])] = a
    return seat_of


def _player_files(files):
    return [f for f in files if f.suffix == ".md" and "摘要" not in f.name]


def _defended(pb):
    """The same deal, but the opponents (East) declared 3NT: we defend."""
    return SimpleNamespace(line=pb.line, direction=pb.direction, room=pb.room,
                           declared=False, result=parse_result("3NE3"))


LEAK = r"IMP|對場|Mean|團隊|分布|候選|理由[甲乙]|[+-]\d"


def test_player_files_do_not_leak(tmp_path):
    _ev, pbs, files = _pack(tmp_path)
    other_rooms = {pb.line.room_result("C" if pb.room == "O" else "O").text.split()[0]
                   for pb in pbs}
    for f in _player_files(files):
        text = f.read_text(encoding="utf-8")
        assert not re.search(LEAK, text), f.name
        for r in other_rooms:
            assert r not in text, f.name
        # auction tables are empty: every row is "| n |  |  |  |  |"
        for line in text.splitlines():
            if re.match(r"^\| \d+ \|", line) and line.count("|") == 6:
                assert re.fullmatch(r"\| \d+ \|(  \|){4}", line), line
        assert "__" not in text  # no underscore blanks: they vanish in Word


def test_seat_is_not_preset(tmp_path):
    _, _, files = _pack(tmp_path)
    sheet = next(f for f in files if f.name == "補記-甲一.md").read_text(encoding="utf-8")
    assert "| 1 | 北／南 |" in sheet  # both seats offered
    assert "這副你坐" not in sheet  # no hand until the seat is known
    assert "題本 v1" in sheet


def test_card_shows_own_hand_only(tmp_path):
    _, pbs, files = _pack(tmp_path)
    deal = pbs[0].line.src.deal.hands
    card_n = next(f for f in files if f.name.endswith("-N.md")).read_text(encoding="utf-8")
    assert hand_text(deal["N"]) in card_n
    for seat in "ESW":
        assert hand_text(deal[seat]) not in card_n


def test_card_kinds_show_the_contract_only_to_defenders(tmp_path):
    _, pbs = _event(tmp_path)
    ours = pbs[0]  # we declared 4S
    assert {card_kind(ours, s) for s in "NS"} == {KIND_RECALL}
    for s in "NS":
        text = "\n".join(card_lines(ours, s))
        assert contract_text(ours) not in text and "4♠" not in text
        assert "我記得的最後合約" in text
    theirs = _defended(ours)  # East declares: South leads, North is the partner
    assert card_kind(theirs, "S") == KIND_LEAD and card_kind(theirs, "N") == KIND_PARTNER
    lead = "\n".join(card_lines(theirs, "S"))
    partner = "\n".join(card_lines(theirs, "N"))
    for text in (lead, partner):
        assert contract_text(theirs) in text
        assert "Pass 嗎" not in text
    assert "我攻的牌" in lead and "打倒要 5 墩" in lead
    assert "第一墩我打算出哪張" in partner and "續攻" in partner


def test_known_seat_puts_the_hand_in_the_sheet(tmp_path):
    _, pbs, files = _pack(tmp_path, seat_of={(1, "甲一"): "S", (1, "甲二"): "N"})
    deal = pbs[0].line.src.deal.hands
    one = next(f for f in files if f.name == "補記-甲一.md").read_text(encoding="utf-8")
    two = next(f for f in files if f.name == "補記-甲二.md").read_text(encoding="utf-8")
    assert hand_text(deal["S"]) in one and hand_text(deal["N"]) not in one
    assert hand_text(deal["N"]) in two and hand_text(deal["S"]) not in two


def test_all_seats_known_gives_one_file_each(tmp_path):
    ev, pbs = _event(tmp_path)
    _, _, files = _pack(tmp_path, _all_seats(pbs), ev_pbs=(ev, pbs))
    assert sorted(f.name for f in files) == sorted(
        ["補記-甲一.md", "補記-甲二.md", "會談紀錄.md", "摘要-交答案後才開.md"])
    assert not (tmp_path / "pack" / "題本-v1" / "題卡").exists()
    deal = pbs[0].line.src.deal.hands
    a, b = ("N", "S") if pbs[0].direction == "NS" else ("E", "W")
    one = (tmp_path / "pack" / "題本-v1" / "補記-甲一.md").read_text(encoding="utf-8")
    assert "（已確認）" in one and "我坐（圈一個）" not in one and "題卡/" not in one
    assert hand_text(deal[b]) in one and hand_text(deal[a]) not in one
    assert not re.search(LEAK, one)
    assert one.count("<!-- 換頁 -->") == 2  # before the second board and the own pick


def test_summary_carries_scores_and_reasons(tmp_path):
    _, _, files = _pack(tmp_path)
    text = next(f for f in files if "摘要" in f.name).read_text(encoding="utf-8")
    assert "本桌對場" in text and "選題理由" in text


# --- a re-run never erases an answer --------------------------------------------------

def test_same_book_is_reused(tmp_path):
    ev, pbs = _event(tmp_path)
    _pack(tmp_path, ev_pbs=(ev, pbs))
    _pack(tmp_path, ev_pbs=(ev, pbs))
    assert sorted(p.name for p in (tmp_path / "pack").iterdir() if p.is_dir()) == ["題本-v1"]


def test_answer_on_a_card_survives_adding_seats(tmp_path):
    ev, pbs = _event(tmp_path)
    _pack(tmp_path, ev_pbs=(ev, pbs))
    card = tmp_path / "pack" / "題本-v1" / "題卡" / "R1B1-S.md"
    card.write_text(card.read_text(encoding="utf-8") + "\n我的答案：開 1♠\n", encoding="utf-8")
    _, _, files = _pack(tmp_path, _all_seats(pbs), ev_pbs=(ev, pbs))
    saved = [f for f in files if "答卷" in f.parts]
    assert len(saved) == 1
    assert saved[0].name.startswith("R1B1-S-甲一-v1-")  # card, who wrote it, book version
    assert "我的答案：開 1♠" in saved[0].read_text(encoding="utf-8")
    assert "我的答案：開 1♠" in card.read_text(encoding="utf-8")  # the book is untouched
    assert (tmp_path / "pack" / "題本-v2" / "補記-甲一.md").exists()
    _pack(tmp_path, _all_seats(pbs), ev_pbs=(ev, pbs))  # a third run copies nothing new
    assert len(list((tmp_path / "pack" / "答卷").iterdir())) == 1


def test_answer_in_the_sheet_survives_a_rerun(tmp_path):
    ev, pbs = _event(tmp_path)
    seats = _all_seats(pbs)
    _pack(tmp_path, seats, ev_pbs=(ev, pbs))
    sheet = tmp_path / "pack" / "題本-v1" / "補記-甲二.md"
    sheet.write_text(sheet.read_text(encoding="utf-8") + "\n同伴可以 Pass\n", encoding="utf-8")
    _, _, files = _pack(tmp_path, seats, ev_pbs=(ev, pbs))
    saved = [f for f in files if "答卷" in f.parts]
    assert [f.name.split("-v1-")[0] for f in saved] == ["補記-甲二"]
    assert "同伴可以 Pass" in saved[0].read_text(encoding="utf-8")
    assert "同伴可以 Pass" in sheet.read_text(encoding="utf-8")
    assert not (tmp_path / "pack" / "題本-v2").exists()  # same blank book: no new version


# --- seats --------------------------------------------------------------------------

def _seats(tmp_path, body):
    p = tmp_path / "seats.tsv"
    p.write_text("round\tname\tseat\n" + body, encoding="utf-8")
    return p


def test_read_seats_accepts_a_full_table(tmp_path):
    got = read_seats(_seats(tmp_path, "1\t甲一\tW\n1\t甲二\tE\n"), NAMES, {1: "EW"})
    assert got == {(1, "甲一"): "W", (1, "甲二"): "E"}


@pytest.mark.parametrize("body, msg", [
    ("1\t甲一\tN\n1\t甲二\tE\n", "你們坐 EW"),
    ("1\t甲一\tE\n1\t甲二\tE\n", "兩人都填 E"),
    ("1\t甲一\tW\n", "缺 甲二"),
    ("1\t乙一\tW\n1\t甲二\tE\n", "不是 --pair"),
    ("2\t甲一\tW\n1\t甲一\tW\n1\t甲二\tE\n", "沒有第 2 圈"),
])
def test_read_seats_stops_on_errors(tmp_path, body, msg):
    with pytest.raises(SeatError, match=msg):
        read_seats(_seats(tmp_path, body), NAMES, {1: "EW"})


# --- printed copy ---------------------------------------------------------------------

@pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc not installed")
def test_word_copy_keeps_every_blank_and_breaks_pages(tmp_path):
    ev, pbs = _event(tmp_path)
    _, _, files = _pack(tmp_path, _all_seats(pbs), docx=True, ev_pbs=(ev, pbs))
    doc = next(f for f in files if f.name == "補記-甲一.docx")
    text = subprocess.run(["pandoc", str(doc), "-t", "plain"], capture_output=True,
                          check=True).stdout.decode("utf-8")
    assert "：，" not in text and "我考慮過的另一個選項" in text and "沒選它的原因" in text
    native = subprocess.run(["pandoc", str(doc), "-t", "native"], capture_output=True,
                            check=True).stdout.decode("utf-8")
    assert native.count("Table") >= 4  # answers sit in tables
    _pack(tmp_path, _all_seats(pbs), docx=True, ev_pbs=(ev, pbs))  # never rewritten
    assert not list((tmp_path / "pack").glob("答卷/*"))


def test_choose_files_by_position(tmp_path):
    _, pbs = _event(tmp_path)  # round 1: two normal boards
    for pb in pbs:  # both boards: team gain, own loss -> candidates of two categories
        pb.field_imp = -6
        pb.line.team_raw = 100
    cands = candidates(pbs)
    a, b = [(pb.line.round, pb.line.board) for pb in pbs]
    for rb in (a, b):
        assert any(c.rb == rb for c in cands[CAT_LOSS])
        assert any(c.rb == rb for c in cands[CAT_ASK])
    assert [c.category for c in choose(cands, [(a, ""), (b, "")])] == [CAT_LOSS, CAT_ASK]
    assert [c.category for c in choose(cands, [(b, ""), (a, "")])] == [CAT_LOSS, CAT_ASK]
    assert [c.rb for c in default_picks(cands)] == [a, b]  # one board once


def test_coach_may_pick_any_board_with_a_reason(tmp_path):
    _, pbs = _event(tmp_path)
    cands = {c: [] for c in (CAT_LOSS, CAT_ASK, CAT_GOOD)}  # no score candidate at all
    wanted = parse_picks("1-1:想看部分合約競叫")
    assert wanted == [((1, 1), "想看部分合約競叫")]
    [c] = choose(cands, wanted, pbs)
    assert c.category == CAT_COACH and "想看部分合約競叫" in c.reason
    with pytest.raises(ValueError, match="理由"):
        choose(cands, parse_picks("1-1"), pbs)
    with pytest.raises(ValueError, match="兩次"):
        choose(cands, parse_picks("1-1:甲,1-1:乙"), pbs)
    with pytest.raises(ValueError, match="實際上場"):
        choose(cands, parse_picks("9-9:沒有這副"), pbs)


def test_captain_list_names_the_boards(tmp_path):
    ev, pbs = _event(tmp_path)
    pb = pbs[0]  # 4SN4 against 3SN4: raw +250, 6 IMPs
    pb.field_imp = 1  # our table near the field: the swing came from the other table
    assert captain_boards(pbs) == [pb]
    text = "\n".join(coach_lines(ev, NAMES, [], candidates(pbs), [], [], pbs))
    assert "| 第 1 圈第 1 牌 | 4SN4 | 3SN4 | +250（團隊 +6 IMP） | +1 |" in text


def test_meeting_record_is_written_once(tmp_path):
    ev, pbs = _event(tmp_path)
    _pack(tmp_path, ev_pbs=(ev, pbs))
    rec = tmp_path / "pack" / "會談紀錄.md"
    text = rec.read_text(encoding="utf-8")
    assert "交卷時間" in text and "第 1 圈第 1 牌" in text and "一週後再測" in text
    rec.write_text(text + "教練寫的\n", encoding="utf-8")
    _pack(tmp_path, ev_pbs=(ev, pbs))
    assert rec.read_text(encoding="utf-8").endswith("教練寫的\n")
