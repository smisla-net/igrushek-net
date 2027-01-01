"""Compact games use the existing leases, room identity, turns and score ledger."""

import asyncio
import re
from collections import Counter
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

import pytest
from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter
from aiogram.methods import EditMessageText
from aiogram.types import Update

from app import db, locales
from app.catalog import GAMES
from app.delivery.emoji_delivery import _change
from app.delivery.telegram import Runtime
from app.model import Invalid
from app.play import drafts, mini, mini_originals, mini_photo, personal, service, ui

USERS = [NS(id=n, first_name="Alex") for n in (101, 102, 103)]
BOT = "sample_game_bot"


def board(key, vocabulary="ru"):
    state = service.new_round(GAMES[key], 101, vocabulary=vocabulary)
    state.update(_animals=["bear", "fox"], _mini="rich")
    return {
        "id": "abcdefghijkl",
        "version": 12,
        "inline_id": "deck",
        "state": state,
        "users": [101, 102],
        "names": ["Alex", "Alex"],
        "game": key,
        "replay": None,
    }


def actions(p):
    wire = re.findall(r' data="([^"]+)"', p.text)
    assert all("!" not in v and "&" not in v and 0 < len(v.encode()) <= 64 for v in wire)
    data = [mini.callback_data(v) for v in wire]
    data += [b.callback_data for row in p.keyboard.inline_keyboard for b in row if b.callback_data]
    assert all(0 < len(v.encode()) <= 64 for v in data)
    return {s.split(":", 3)[3] for s in data if s.startswith("g:")}


@pytest.mark.parametrize("lang", ["ru", "en", "zh"])
@pytest.mark.parametrize("key", ["ttt", "tttfour", "misere", "echo"])
async def test_mark_buttons_identify_owner_without_changing_turn_or_board(key, lang):
    m = board(key)
    state = m["state"]
    with locales.using(lang):
        for seat in (0, 1):
            move = next(a for row in GAMES[key].view(state).rows for _, a in row if a != "-")
            GAMES[key].play(state, seat, move)
        before = deepcopy(m)
        screen = mini.render(m, BOT)
        assert "<br><br>" in screen.text.split("</p>", 1)[0]
        for seat, mark in enumerate(("✕", "◯")):
            assert f'm.piece{seat}">{mark}</tg-button>' in screen.text
            data = mini.callback_data(control(m, f"!piece{seat}"))
            note, alert = await service.move(
                None, m, USERS[1 - seat], m["version"], data.rsplit(":", 1)[1]
            )
            assert ("🐻", "🦊")[seat] in note and not alert
            assert m == before


@pytest.mark.parametrize("lang", ["ru", "en", "zh"])
def test_echo_tip_uses_visible_position_for_each_seat(lang):
    m = board("echo")
    state = m["state"]
    for cell in ("a3", "a2", "b2", "b3", "c3", "a1"):
        GAMES["echo"].play(state, state["turn"], cell)
    with locales.using(lang):
        for seat, cell in enumerate((0, 3)):
            hint = personal.tip(m, m["users"][seat])
            assert locales.msg(f"mini_boards.cell.{cell}") in hint
            assert ("✕", "◯")[seat] in hint and "•" in hint
            assert "a3" not in hint and "a2" not in hint
            assert len(hint.encode("utf-16-le")) <= 390
        assert len({locales.msg(f"mini_boards.cell.{i}") for i in range(9)}) == 9


@pytest.mark.parametrize("lang", ["ru", "en", "zh"])
@pytest.mark.parametrize("key,colour", [("draughts", "⚪"), ("giveaway", "⚪"), ("pool", "⚫")])
def test_checkers_explain_neutral_marker_and_private_actions(key, colour, lang):
    m = board(key)
    state = m["state"]
    with locales.using(lang):
        for fallback in (False, True):
            caption = mini.render(m, BOT, fallback=fallback).text
            assert (
                colour
                + " "
                + locales.msg(
                    "mini_boards.giveaway" if key == "giveaway" else "mini_boards.choose_checker", "🔘"
                )
                in caption
            )
        assert locales.msg("mini_boards.choose_checker", "🔘") in personal.tip(m, 101)
        GAMES[key].play(state, 0, "sa3")
        tip = personal.tip(m, 101)
        assert "🔵" in tip and "🟢" in tip and "🔘" not in tip
        assert "🔵" not in personal.tip(m, 102)
        assert len(tip.encode("utf-16-le")) <= 390


def assert_controls(m):
    key, s = m["game"], m["state"]
    before = deepcopy(m)
    rich = mini.render(m, BOT)
    plain = mini.render(m, BOT, fallback=True)
    assert m == before
    # Outgoing buttons in Web K can get a white label on white on either surface.
    assert set(re.findall(r'<tg-button [^>]*style="([^"]+)"', rich.text)) <= {"link"}
    for page in (rich, plain):
        assert not any(b.style == "primary" for row in page.keyboard.inline_keyboard for b in row)
    photo = key in mini_photo.GAMES
    assert rich.image and plain.image == b""
    if photo:
        assert rich.image.startswith(b"\xff\xd8") and "<table" not in rich.text
    assert "<tg-button" not in plain.text and "<details>" not in plain.text
    if "result" in s:
        assert "!again" in actions(rich) and "!again" in actions(plain)
        return
    assert "!keys" in actions(rich) and "!rich" in actions(plain)
    assert len(rich.keyboard.inline_keyboard) == (2 if photo else 1)
    assert "<details>" in rich.text and "<details open" not in rich.text
    key_panel = mini.render(m | {"state": s | {"_mini": "keys"}}, BOT)
    for p in (rich, plain, key_panel):
        available = actions(p)
        legal = {action for row in GAMES[key].view(s).rows for _, action in row if action != "-"}
        if key == "radio":
            # A second, native way to read the same private radar on Web.
            legal.add("?brief")
        if "input" in legal:
            legal.remove("input")
            if drafts.typing(GAMES[key], s):
                legal.update({"~" + c.lower() for row in drafts.layout(s) for c in row})
                legal.update({"~del", "~clear", "~show", "~ok"})
                if "_lexicon" not in s:
                    legal.add("~ё")
            else:
                legal.add("~open")
        if photo and p is rich:
            # The image contains no playable squares. Only personal popups
            # are available before the move panel is opened.
            assert {a for a in available if not a.startswith("!")} == {
                a for a in legal if a.startswith("?")
            }
        else:
            assert legal == {a for a in available if not a.startswith("!")}
        assert {"!rules", "!example", "!who", "!tip", "!give", "!sync"} <= available
        toolbar = {b.callback_data.rsplit(":", 1)[1]: b for b in p.keyboard.inline_keyboard[-1]}
        assert {"!who", "!tip", "!give"} <= toolbar.keys()
        assert toolbar["!give"].style == "danger"


@pytest.mark.parametrize("lang", ["ru", "en", "zh"])
@pytest.mark.parametrize("key", sorted(mini.GAMES))
async def test_every_game_has_a_localized_guide_and_direct_controls(lang, key):
    with locales.using(lang):
        m = board(key, lang)
        assert_controls(m)
        p = mini.render(m, BOT)
        assert locales.msg("mini.help") in p.text
        sample = mini.callback_data(control(m, "!example")).rsplit(":", 1)[1]
        before = deepcopy(m)
        example, alert = await service.move(None, m, USERS[0], m["version"], sample)
        assert alert and m == before
        assert example == locales.msg("ui.example_move") + locales.msg("mini_examples." + key)
        assert len(example.encode("utf-16-le")) <= 390
        assert not any(symbol in example for symbol in ("①", "②", "—"))
        if lang != "ru":
            assert not re.search("[а-яА-ЯёЁ]", example)
        assert f"https://t.me/{BOT}?start=match_{m['id']}" in p.text
        m["state"].update(result=4 if GAMES[key].cooperative else 1, _retired=0)
        assert_controls(m)
        assert "🐻 Alex" in mini.render(m, BOT).text


def test_puzzles_show_state_without_client_button_colours():
    m = board("merge")
    GAMES["merge"].play(m["state"], 0, "s1")
    value = m["state"]["board"][1]
    text = mini.render(m, BOT).text
    assert f">[{value}]</tg-button>" in text and f">›{value}</tg-button>" in text
    native = mini.render(m, BOT, fallback=True).keyboard.inline_keyboard
    assert [b.style for b in native[0][1:3]] == [None, "success"]
    assert [b.text for b in native[0][1:3]] == [f"[{value}]", f"›{value}"]

    m = board("pipes")
    m["state"].update(source=0, sink=15, board=[2, 10, 5, *([3] * 12), 8])
    text = mini.render(m, BOT).text
    assert ">💧</tg-button>" in text and ">🌱</tg-button>" in text
    assert ">🔹━</tg-button>" in text and ">┃</tg-button>" in text
    assert text.count("🔹") == 1
    native = mini.render(m, BOT, fallback=True).keyboard.inline_keyboard
    assert native[0][1].text == "🔹━"

    m = board("slide")
    m["state"]["board"] = [1, 2, 3, 4, 5, 6, 0, 7, 8]
    text = mini.render(m, BOT).text
    assert ">✅1</tg-button>" in text and ">7 ←</tg-button>" in text
    m["state"]["board"] = [4, 3, 1, 0, 5, 2, 7, 8, 6]
    rich = mini.render(m, BOT)
    native = mini.render(m, BOT, fallback=True)
    assert rich.text.count("✅") == 3
    assert ">✅5 ←</tg-button>" in rich.text and ">✅7 ↑</tg-button>" in rich.text
    assert native.keyboard.inline_keyboard[1][1].text == "✅5 ←"
    assert native.keyboard.inline_keyboard[2][0].text == "✅7 ↑"
    for layout in (rich, native):
        assert {a for a in actions(layout) if a.startswith("n")} == {"n4", "n5", "n7"}


@pytest.mark.parametrize("lang", ["ru", "en", "zh"])
def test_mini_merge_explains_visible_selected_and_neighbor_marks(lang):
    m = board("merge", lang)
    with locales.using(lang):
        GAMES["merge"].play(m["state"], 0, "s1")
        n = m["state"]["board"][1]
        for fallback in (False, True):
            text = mini.render(m, BOT, fallback=fallback).text
            assert f"›{n}" in text and f"[{n}]" in text and f"+{2 * n}" in text


@pytest.mark.parametrize("lang", ["ru", "en", "zh"])
def test_mini_snakes_distinguish_open_directions_from_blocked_ones(lang):
    m = board("snake", lang)
    with locales.using(lang):
        for seat in (0, 1):
            m["state"]["turn"] = seat
            rich = mini.render(m, BOT)
            native = mini.render(m, BOT, fallback=True)
            arrows = native.keyboard.inline_keyboard[0]
            assert len(arrows) == 4
            blocked = arrows[0 if seat == 0 else 3]
            assert blocked.text == "×" and blocked.disabled and not blocked.callback_data
            assert ">×</tg-button>" in rich.text and "🟢" in native.text
            assert "×" in mini.guide(m) and "🟢" in mini.guide(m)


@pytest.mark.parametrize("lang", ["ru", "en", "zh"])
@pytest.mark.parametrize("correct", [False, True])
async def test_sudoku_tap_reports_the_public_digit_and_points(lang, correct, monkeypatch):
    monkeypatch.setattr(db, "persist", AsyncMock())
    with locales.using(lang):
        m = board("sudoku", lang)
        s = m["state"]
        i = s["board"].index(0)
        digit = s["solution"][i]
        guess = digit if correct else digit % 4 + 1
        await service.move(None, m, USERS[0], m["version"], f"s{i}")
        response, alert = await service.move(None, m, USERS[0], m["version"], f"d{i}x{guess}")
        assert not alert
        feedback, next_up = response.splitlines()
        assert feedback.startswith("🐻 ") and "🦊" in next_up
        assert feedback.endswith(str(s["scores"][0]) if correct else str(digit))
        assert ("🟩" if correct else "🟧") in feedback
        assert feedback in mini.render(m, BOT).text
        mark = "✓" if correct else "×"
        assert f">{mark}{digit}</tg-button>" in mini.render(m, BOT).text
        assert lang == "ru" or not re.search("[а-яА-ЯёЁ]", response)
        j = s["board"].index(0)
        for tap in (f"s{j}", "cancel"):
            response, _ = await service.move(None, m, USERS[1], m["version"], tap)
            assert feedback not in response
        s["board"] = s["solution"].copy()
        s["board"][j] = 0
        await service.move(None, m, USERS[1], m["version"], f"s{j}")
        response, alert = await service.move(None, m, USERS[1], m["version"], f"d{j}x{s['solution'][j]}")
        final, result = response.splitlines()
        assert not alert and final.endswith("+4")
        assert "🏆" in result and "🦊" in result and "⏩" not in result


@pytest.mark.parametrize("lang,deck", [("ru", "zh"), ("en", "ru"), ("zh", "en")])
@pytest.mark.parametrize("key", ["wave", "keys", "letters", "clues", "fifth"])
async def test_word_examples_use_no_foreign_answer_when_languages_differ(lang, deck, key):
    with locales.using(lang):
        m = board(key, deck)
        example, alert = await service.move(None, m, USERS[1], 12, "!example")
        assert alert and len(example.encode("utf-16-le")) <= 390
        assert locales.msg("mini_words.deck." + deck) in example
        assert locales.msg("mini_words.mixed." + key) in example


@pytest.mark.parametrize("lang", ["ru", "en", "zh"])
@pytest.mark.parametrize("key", sorted(mini_originals.GAMES))
def test_original_game_from_first_to_last_action(lang, key):
    m = board(key)
    game = GAMES[key]
    with locales.using(lang):
        for _ in range(50):
            assert_controls(m)
            s = m["state"]
            if "result" in s:
                return
            moves = [a for row in game.view(s).rows for _, a in row if a != "-"]
            game.play(s, s["turn"], moves[0])
            m["version"] += 1
    pytest.fail("No result after 50 taps")


def test_no_private_state_or_user_markup_in_rich_html():
    m = board("cipher")
    m["names"][0] = '<tg-button data="x"> &'
    m["state"]["codes"] = ["165", "324"]
    for rich in (True, False):
        p = mini.render(m, BOT, fallback=not rich)
        assert "&lt;tg-button" in p.text and 'data="x"' not in p.text
        assert "165" not in p.text and "324" not in p.text
        assert "?code" in actions(p) and "?notes" in actions(p)
    for action in "123":
        GAMES["cipher"].play(m["state"], 0, action)
    p = mini.render(m, BOT)
    assert p.image and "123" in p.text
    entry = locales.msg("mini.feedback", "🐻", "123", 1, 1)
    # After the turn changes, the public record remains available on demand.
    assert entry in p.text.partition("<details>")[2]
    other = mini.render(m, BOT, fallback=True)
    assert entry not in other.text and "?notes" in actions(other)
    for digit in "456":
        GAMES["cipher"].play(m["state"], 1, digit)
    own = mini.render(m, BOT, fallback=True).text
    assert entry in own and "456" not in own
    for body in (p.text, other.text, own):
        assert "165" not in body and "324" not in body
    m["state"].update(_retired=1, result=0)
    assert locales.msg("mini.reveal", "🐻", "165", "🦊", "324") in mini.render(m, BOT).text


@pytest.mark.parametrize("lang", ["ru", "en", "zh"])
def test_mini_mines_explains_area_scoring_and_penalties_without_hidden_flags(lang):
    m = board("mines", lang)
    mine, clear = ("Б1", "Е6") if lang == "ru" else ("B1", "F6")
    s = m["state"]
    s.update(open=[0], mines=[1, 2, 3, 4, 5, 6], private_flags=[[], []])
    with locales.using(lang):
        GAMES["mines"].play(s, 0, "c1")
        for fallback in (False, True):
            text = mini.render(m, BOT, fallback=fallback).text
            assert f"🐻 {mine} · " + locales.msg("tactics.mines.mine_2") in text
        GAMES["mines"].play(s, 1, "c35")
        count = len(s["open"]) - 2
        assert count > 1
        for fallback in (False, True):
            text = mini.render(m, BOT, fallback=fallback).text
            assert f"🦊 {clear} · " + locales.msg("mini.opened_area", count) in text


@pytest.mark.parametrize("lang", ["ru", "en", "zh"])
@pytest.mark.parametrize("key", ["dig", "fifth", "wave", "courier"])
def test_mini_header_distinguishes_coordination_from_independent_votes(lang, key):
    m = board(key, lang)
    with locales.using(lang):
        for fallback in (True, False):
            text = mini.render(m, BOT, fallback=fallback).text
            together = key in ("dig", "fifth")
            assert (locales.msg("mini.team_choice") in text) is together
            assert (locales.msg("ui.both_choose_in_secret") in text) is not together


def test_mine_flags_and_numbers_preserve_ownership():
    m = board("mines")
    game, s = GAMES["mines"], m["state"]
    for action in ("flag", "c8", "flag", "c8", "private", "c12", "flag", "cancel"):
        assert_controls(m)
        game.play(s, s["turn"], action)
    assert "!cell12" in actions(mini.render(m, BOT, fallback=True))
    # Public display depends on open cells only, including hidden predictions.
    before = mini.render(m, BOT)
    s["private_flags"][0] = [4]
    assert mini.render(m, BOT) == before


@pytest.mark.parametrize("lang", ("ru", "en", "zh"))
@pytest.mark.parametrize(
    ("key", "move", "obsolete"),
    [
        ("mines", "private", r"точк|«·»|\bdots?\b|圆点|「·」"),
        ("merge", "s1", r"🟢|🔵"),
        ("snake", None, r"зел[её]н|\bgreen\b|绿色"),
    ],
)
def test_hints_describe_the_action_in_both_layouts(lang, key, move, obsolete):
    m = board(key)
    with locales.using(lang):
        for step in (None, move):
            if step:
                GAMES[key].play(m["state"], 0, step)
            for layout in ("rich", "keys"):
                m["state"]["_mini"] = layout
                texts = [service.match_rules(m), locales.example(key)]
                texts.extend(personal.tip(m, uid) for uid in m["users"])
                for text in texts:
                    assert text and not re.search(obsolete, text, re.IGNORECASE)
                    if lang != "ru":
                        assert not re.search("[а-яё]", text)


async def press(pool, user, data, room="two"):
    c = NS(from_user=USERS[user], inline_message_id="deck", message=None, chat_instance=room, data=data)
    async with pool.acquire() as conn, conn.transaction():
        return await service.callback(conn, c)


async def match(pool):
    return await db.game_by_id(pool, service.slot("deck"))


async def joined(pool, key):
    (offer,) = await service.inline(pool, NS(query=key, from_user=USERS[0]), {})
    await press(pool, 1, offer.id)
    return await match(pool)


def control(m, action):
    screen = mini.render(m, BOT)
    wire = re.findall(r' data="([^"]+)"', screen.text)
    wire += [b.callback_data for row in screen.keyboard.inline_keyboard for b in row if b.callback_data]
    return next(v for v in wire if mini.callback_data(v) == f"g:{m['id']}:{m['version']}:{action}")


@pytest.mark.parametrize("key", ("cipher", "unique"))
async def test_fast_digits_are_scoped_to_one_entry_and_seat(sql, key):
    initial = await joined(sql, key)
    if key == "cipher":
        await press(sql, 0, control(initial, "!keys"))
        initial = await match(sql)
    old = [control(initial, n) for n in "1234"]
    for button in old[:2]:
        await press(sql, 0, button)
    with pytest.raises(Invalid):
        await press(sql, 0, old[0])
    with pytest.raises(Invalid):
        await press(sql, 1, old[2])
    await press(sql, 0, control(await match(sql), "undo"))
    with pytest.raises(Invalid):
        await press(sql, 0, old[2])
    remaining = await match(sql)
    await press(sql, 0, control(remaining, "2"))
    response, alert = await press(sql, 0, control(remaining, "3"))
    if key == "unique":
        assert "1 2 3" in response and not alert
        before = await match(sql)
        await press(sql, 0, control(before, "ok"))
    current = await match(sql)
    assert current["state"]["turn"] == 1
    with pytest.raises(Invalid):
        await press(sql, 1, old[3])
    assert await match(sql) == current


async def test_secret_word_entry_is_private_across_layouts_and_simultaneous_submit(sql):
    initial = await joined(sql, "wave")
    await press(sql, 0, control(initial, "!keys"))
    initial = await match(sql)
    word = "селезень"
    assert word not in initial["state"]["pair"]
    for i, c in enumerate(word):
        raw = control(initial, "~" + c)
        # The keypad is native. Only embedded buttons need ASCII encoding.
        assert raw.endswith(":~" + c) and len(raw.encode()) <= 64
        for seat in (0, 1):
            if seat or i < 3:
                await press(sql, seat, mini.callback_data(raw))
    m = await match(sql)
    assert mini.render(m, BOT) == mini.render(initial, BOT)
    for style in ("!rich", "!keys"):
        await press(sql, 1, control(m, style))
        m = await match(sql)
        assert m["state"]["_drafts"] == [word[:3], word]
        assert word.upper() not in mini.render(m, BOT).text
    submit = mini.callback_data(control(m, "~ok"))
    await press(sql, 1, submit)
    assert word.upper() not in mini.render(await match(sql), BOT).text
    with pytest.raises(Invalid):
        await press(sql, 1, submit)
    for c in word[3:]:
        await press(sql, 0, mini.callback_data(control(m, "~" + c)))
    await press(sql, 0, submit)
    end = await match(sql)
    assert end["state"]["result"] == 3 and "_drafts" not in end["state"]
    assert word.upper() in mini.render(end, BOT).text


@pytest.mark.parametrize("lang", ["ru", "en", "zh"])
def test_capture_identifies_the_active_colour_and_explains_skipped_turns(lang):
    m = board("capture")
    state = m["state"]
    with locales.using(lang):
        for seat, color, animal in ((0, "🔵", "🐻"), (1, "🟠", "🦊")):
            for fallback in (False, True):
                text = mini.render(m, BOT, fallback=fallback).text
                assert locales.msg("mini_tactics.capture", player=animal, color=color) in text
                if seat:
                    assert "+1" in text
            if not seat:
                GAMES["capture"].play(state, seat, "c1")
        # With only the corner fortress left, orange cannot play again.
        state.update(board=[0] * 22 + [None, None, 1], turn=0)
        GAMES["capture"].play(state, 0, "c23")
        assert state["turn"] == 0 and "result" not in state
        for fallback in (False, True):
            text = mini.render(m, BOT, fallback=fallback).text
            assert locales.msg("tactics.capture.your_rival_has_no_move") in text


@pytest.mark.parametrize(
    "key", ["chess", "gomoku", "pool", "fleet", "radio", "wave", "keys", "boxes", "capture"]
)
def test_wide_rich_rows_never_need_horizontal_table_scrolling(key):
    m = board(key)
    html = mini.render(m, BOT).text
    rows = re.findall(r"<tr>(.*?)</tr>", html)
    if key in mini_photo.GAMES:
        assert not rows and mini.render(m, BOT).image
    else:
        assert rows
    for row in rows:
        assert row.count("<td") == 1
        assert row.count("<tg-button ") <= 8
    for group in re.findall(r"<tg-button-row>(.*?)</tg-button-row>", html):
        assert group.count("<tg-button ") <= 4


@pytest.mark.parametrize("key", ["wave", "keys", "clues", "letters"])
@pytest.mark.parametrize("lang", ["ru", "en", "zh"])
def test_word_entry_has_one_tap_inline_input_and_an_optional_private_pad(key, lang):
    m = board(key)
    m["state"].update(service.new_round(GAMES[key], 101, vocabulary=lang))
    if key == "letters":
        m["state"]["_typing"] = True
    with locales.using(lang):
        full = mini.render(m, BOT)
        native = mini.render(m, BOT, fallback=True)
        selector = f"{locales.msg('play.move')} {m['id']} {m['version']} "
        if key == "wave":
            choose, guide = full.text.split("<details>")
            assert locales.msg("mini.photo.choose_word") in choose
            assert any(
                b.switch_inline_query_current_chat == selector for b in full.keyboard.inline_keyboard[0]
            )
            assert "!keys" in actions(full) and "~ok" not in actions(full)
            assert len(full.keyboard.inline_keyboard) == 2
            m["state"]["_mini"] = "keys"
            keypad = mini.render(m, BOT)
            assert {"~show", "~ok"} <= actions(keypad)
            assert locales.msg("mini_words.wait") in keypad.text
            assert locales.msg("mini.help") in guide and "m.rules" in guide
        else:
            choose, keypad, guide = full.text.split("<details>")
            assert f'type="switch_inline_query_current_chat" query="{selector}"' in choose
            assert locales.msg("mini_words.choose") in choose
            assert "<table" not in choose and "d.show" not in choose
            assert locales.msg("mini_words.by_letter") in keypad
            assert locales.msg("mini_words.wait") in keypad and "<table" in keypad
            assert "d.show" in keypad and "d.ok" in keypad and keypad.endswith("</details>")
            assert locales.msg("mini.help") in guide and "m.rules" in guide
            assert len(full.keyboard.inline_keyboard) == 1
        keys = [b for row in native.keyboard.inline_keyboard for b in row]
        assert [b.style for b in keys if b.switch_inline_query_current_chat == selector] == [None]
        assert {"~show", "~ok"} <= actions(native)


@pytest.mark.parametrize(
    ("host", "guest", "cols"), [("en", "ru", "ABCDEF"), ("zh", "en", "ABCDEF"), ("ru", "zh", "АБВГДЕ")]
)
async def test_mixed_languages_keep_one_radar_and_private_chart(host, guest, cols, monkeypatch):
    def capture(title, group, icon, names, view, *args, **kwargs):
        if group == "coop":
            assert kwargs["viewer"] == 1 and kwargs["turn"] == 0
            assert not kwargs.get("private")  # The "Your fleet" / "Opponent" labels are for duels.
        return view

    monkeypatch.setattr(personal.picture, "board", capture)
    axis = "ru" if host == "ru" else "latin"
    for key, cmd in (("radio", "?radar"), ("fleet", "?map")):
        m = board(key)
        s = service.new_round(GAMES[key], USERS[0].id, vocabulary=host)
        s.update(_animals=["bear", "fox"], _mini="rich")
        m["state"] = s
        m["names"] = ["Б2", "Eli"]
        with locales.using(guest):
            reply, alert = await service.move(None, m, USERS[1], 12, cmd)
            assert alert
            assert isinstance(reply, ui.PrivateMap) and reply.game == key
            assert reply.render().coords == axis
            reply = reply.fallback
            assert " ".join(cols) not in reply
            if key == "fleet":
                for ship in s["ships"][1]:
                    addresses = " ".join(f"{cols[pos % 6]}{pos // 6 + 1}" for pos in ship)
                    assert f"⚓ {addresses}" in reply
            else:
                assert reply.splitlines()[1].split()[1][::2] == cols
            assert personal.screen(m, USERS[1].id).image.coords == axis
        with locales.using(host):
            assert "Б2" in mini.render(m, BOT).text
            if key == "radio":
                assert f"⚓ {cols[-1]}1" in mini.render(m, BOT).text


@pytest.mark.parametrize("lang", ["ru", "en", "zh"])
@pytest.mark.parametrize("seat", [0, 1])
async def test_radio_chart_is_ephemeral_and_never_combines_hazards(lang, seat):
    bot = AsyncMock()
    rt = Runtime(bot, None, "https://example.invalid", webhook=True)
    cb = NS(id="radar", data="g:abcdefghijkl:12:?radar")
    m = board("radio")
    s = service.new_round(GAMES["radio"], USERS[0].id, vocabulary=lang)
    s.update(_animals=["bear", "fox"], _mini="rich", course=24, turn=1)
    m["state"] = s
    with locales.using(lang):
        first, alert = await service.move(None, m, USERS[seat], 12, "?radar")
        assert alert and isinstance(first, ui.PrivateMap)
        assert first.turn == 1
        before = deepcopy(m)
        brief, popup = await service.move(None, m, USERS[seat], 12, "?brief")
        assert popup and brief == first.fallback
        with pytest.raises(Invalid):
            await service.move(None, m, NS(id=-1), 12, "?brief")
        assert m == before
        assert first.title == locales.msg("ui.mine_map" if seat == 0 else "ui.current_map")
        assert first.fallback.splitlines()[0] in first.caption
        assert "А Б В Г Д Е" not in first.fallback and "A B C D E F" not in first.fallback
        assert len(first.fallback.encode("utf-16-le")) <= 390
        s["drift" if seat == 0 else "mines"] = []
        second, _ = await service.move(None, m, USERS[seat], 12, "?radar")
        assert first.view == second.view and first.fallback == second.fallback
        assert first.render() == second.render()
        await rt.answer(cb, first, alert)
        delivery = bot.send_photo.await_args.kwargs
        assert delivery["protect_content"] and delivery["chat_id"] is None
        assert delivery["ephemeral_message_parameters"].callback_query_id == cb.id
        assert delivery["caption"] == first.caption
        toast = bot.answer_callback_query.await_args.kwargs
        assert not toast["show_alert"] and locales.msg("mini_tactics.brief") in toast["text"]
        assert first.fallback not in toast["text"]
        bot.send_message.assert_not_awaited()
        assert not rt.mini_covers and not rt.uploader.cache
        bot.send_photo.side_effect = TelegramBadRequest(
            method=EditMessageText(text="x"), message="no photo"
        )
        await rt.answer(cb, second, alert)
        reply = bot.answer_callback_query.await_args.kwargs
        assert reply["show_alert"] and reply["text"] == first.fallback


@pytest.mark.parametrize("lang", ["ru", "en", "zh"])
async def test_mini_clues_use_directions_from_the_number(lang):
    m = board("mines")
    m["state"].update(open=[0, 6, 7], mines=[1, 9, 11, 13, 14, 26], flags=[1])
    with locales.using(lang):
        clue, alert = await service.move(None, m, USERS[1], 12, "!cell0")
        assert alert and "→" in clue and "Б1" not in clue
        assert locales.msg("tactics.mines.this_square_is_mined") in clue
        m["state"].pop("_mini")
        normal, _ = await service.move(None, m, USERS[1], 12, "!cell0")
        assert "Б1" in normal and "→" not in normal


async def test_rich_cell_callbacks_from_new_and_already_sent_messages(sql):
    rt = Runtime(AsyncMock(), sql, "https://example.invalid", webhook=True)
    m = board("mines")
    m["state"].update(open=[0, 6, 7], mines=[1, 9, 11, 13, 14, 26], flags=[1])
    await sql.execute(
        """INSERT INTO matches(id,game,users,names,inline_id,room,state,version)
           VALUES($1,'mines',$2,$3,'deck','two',$4,12)""",
        m["id"],
        m["users"],
        m["names"],
        m["state"],
    )
    original = "g:abcdefghijkl:12:!cell0"
    assert original in [
        b.callback_data for r in mini.render(m, BOT, fallback=True).keyboard.inline_keyboard for b in r
    ]
    data = "g:abcdefghijkl:12:m.cell0"
    assert mini.callback_data(data) == original
    for i, wire in enumerate((data, original.replace("!", "&#33;"), original), start=1):
        update = Update.model_validate(
            {
                "update_id": i,
                "callback_query": {
                    "id": str(i),
                    "data": wire,
                    "inline_message_id": "deck",
                    "chat_instance": "two",
                    "from": {"id": 102, "first_name": "Alex", "is_bot": False, "language_code": "ru"},
                },
            }
        )
        answer = await rt.event(update, webhook=True)
        assert answer["show_alert"] and "→" in answer["text"]
        assert update.callback_query.data == wire
    assert (await db.game_by_id(sql, m["id"]))["version"] == 12
    for action in ("m.again", "&#33;pick.1", "m.give:1", "m.who", "m.cell123", "text:&#33;tip"):
        wire = f"g:abcdefghijkl:12:{action}"
        assert mini.callback_data(wire) == wire


async def test_opt_in_invitation_turns_and_rematch(sql):
    async def find(q):
        return await service.inline(sql, NS(query=q, from_user=USERS[0]), {})

    for query in ("мини", " mini ", "迷你", "rich"):
        assert {o.id.split(":")[-1] for o in await find(query)} == mini.GAMES
    assert len(await find("")) == len(GAMES) + 4
    assert (await find("мини chess"))[0].id.endswith(":chess")
    assert (await find("мини xyz_not_a_game"))[0].id == "tip"
    offer = (await find("мини ttt"))[0]
    async with sql.acquire() as conn, conn.transaction():
        await service.chosen(conn, NS(from_user=USERS[0], result_id=offer.id, inline_message_id="deck"))
    assert not await sql.fetchval("select count(*) from delivery")
    await press(sql, 1, offer.id)
    m = await match(sql)
    assert mini.enabled(m)

    def tap(m, a):
        return f"g:{m['id']}:{m['version']}:{a}"

    for actor, room, action in ((0, "other", "!keys"), (2, "two", "!keys"), (1, "two", "a3")):
        with pytest.raises(Invalid):
            await press(sql, actor, tap(m, action), room)
    await press(sql, 0, tap(m, "a3"))
    with pytest.raises(Invalid):
        await press(sql, 1, tap(m, "!keys"))
    for action in ("!keys", "!rich"):
        await press(sql, 0, tap(await match(sql), action))
        m = await match(sql)
        assert m["state"]["_mini"] == action[1:]
        assert m["state"]["turn"] == 1 and m["state"]["moves"] == 1
    for i, a in enumerate(("a2", "b3", "b2", "c3")):
        await press(sql, 1 - i % 2, tap(await match(sql), a))
    assert (await match(sql))["state"]["result"] == 0
    for actor, a in ((0, "!keys"), (1, "!again"), (0, "!again")):
        await press(sql, actor, tap(await match(sql), a))
    m = await match(sql)
    assert m["state"]["_mini"] == "keys" and m["state"]["moves"] == 0
    assert m["users"] == [102, 101]
    assert await sql.fetchval("SELECT sum(played) FROM scores WHERE game='ttt'") == 2


@pytest.mark.parametrize("failure", [None, "not modified", "can't parse entities"])
async def test_one_edit_even_when_media_is_deferred(failure):
    m = board("ttt")
    bot = AsyncMock()
    rt = Runtime(bot, None, "https://example.invalid", webhook=True)
    rt.username = BOT
    if failure:
        bot.edit_message_text.side_effect = [
            TelegramBadRequest(method=EditMessageText(text="x"), message=failure),
            True,
        ]
    rt.uploader.prepare = AsyncMock(return_value="score")
    rt.outbound = Mock()
    assert await rt.screen("m:" + m["id"], snapshot=m, defer=True)
    bot.edit_message_text.assert_not_awaited()
    rt.outbound = None
    await rt.screen("m:" + m["id"], snapshot=m)
    calls = bot.edit_message_text.await_args_list
    assert len(calls) == (2 if failure == "can't parse entities" else 1)
    args = calls[0].kwargs.copy()
    args.pop("request_timeout")
    method = EditMessageText(**args)
    assert method.inline_message_id == m["inline_id"] and method.text is None
    assert (
        _change(method, False).rich_message.html
        == '<img src="tg://photo?id=field"/>' + mini.render(m, BOT).text
    )
    assert _change(method, True).rich_message.html.count(
        "callback_data"
    ) == method.rich_message.html.count("callback_data")
    if len(calls) > 1:
        assert calls[-1].kwargs["rich_message"] is None and "<tg-button" not in calls[-1].kwargs["text"]
    bot.edit_message_caption.assert_not_awaited()
    bot.edit_message_media.assert_not_awaited()


async def test_flood_wait_does_not_trigger_an_extra_edit():
    bot = AsyncMock()
    rt = Runtime(bot, None, "https://example.invalid")
    bot.edit_message_text.side_effect = TelegramRetryAfter(
        method=EditMessageText(text="x"), message="slow", retry_after=2
    )
    with pytest.raises(TelegramRetryAfter):
        await rt.screen("m:abcdefghijkl", snapshot=board("ttt"))
    assert bot.edit_message_text.await_count == 1


@pytest.mark.parametrize("lang", ["ru", "en", "zh"])
@pytest.mark.parametrize("tie", [False, True])
def test_cipher_compact_history_and_exact_reveal(lang, tie):
    m = board("cipher")
    s = m["state"]
    s.update(codes=["452", "152"], _animals=["panda", "koala"], _mini="keys")

    def type_guess(seat, digits):
        for digit in digits:
            GAMES["cipher"].play(s, seat, digit)
        return mini.render(m, BOT).text

    with locales.using(lang):
        first = type_guess(0, "154")
        face, disclosure = first.split("<details>", 1)
        assert "154" not in face and "154" in disclosure
        assert "⏩" in first and "🐨 Alex" in first and "♻️" in first and "□ □ □" in first
        assert locales.msg("mini.feedback", "🐼", "154", 2, 0) in first
        assert "🔓" not in first and "452" not in first and "152" not in first
        assert all(
            row.count("<tg-button ") <= 3
            for row in re.findall(r"<tg-button-row>(.*?)</tg-button-row>", first)
        )
        second = type_guess(1, "631")
        face, disclosure = second.split("<details>", 1)
        assert "154" in face and "631" not in face and "631" in disclosure
        draft = type_guess(0, "15")
        assert "1 5 □" in draft and "undo" in actions(mini.render(m, BOT))
        waiting = type_guess(0, "2")
        assert locales.msg("mini.solved") in waiting and "🔓" not in waiting and "452" not in waiting
        final = type_guess(1, "452" if tie else "654")
        assert "🎉" in final and "⏩" not in final
        assert locales.msg("mini.reveal", "🐼", "452", "🐨", "152") in final.partition("<details>")[0]
        assert locales.msg("mini.photo.all_guesses", 4) in final
        assert mini.render(m, BOT).image
        final = mini.render(m, BOT, fallback=True).text
        assert locales.msg("mini.feedback", "🐼", "152", 3, 0) in final
        if tie:
            assert locales.msg("mini.both_solved", 2) in final
            assert locales.msg("mini.feedback", "🐨", "452", 3, 0) in final
            assert locales.msg("ui.draw") in final and "🏆" not in final
        else:
            assert "🏆" in final and locales.msg("mini.feedback", "🐨", "654", 1, 1) in final
        assert "154" in final and "631" in final


async def test_auto_recommends_classic_chess_and_standard_elsewhere(sql):
    results = await service.inline(sql, NS(query="", from_user=USERS[0]), {})
    opened = set()
    async with sql.acquire() as conn, conn.transaction():
        for item in results:
            key = item.id.split(":")[-1]
            if key not in GAMES:
                continue
            await service.invite(conn, key, item.id, USERS[0])
            m = await db.game_by_id(conn, service.slot(key))
            if mini.enabled(m):
                opened.add(key)
        assert opened == mini.GAMES - {"chess"}
        assert not await conn.fetchval("SELECT count(*) FROM profiles")


def test_layout_has_one_static_picture_and_localized_controls():
    from io import BytesIO

    from PIL import Image

    from app.management import audience

    pictures = set()
    for lang in ("ru", "en", "zh"):
        with locales.using(lang):
            for classic in (False, True):
                page = audience.layout({"classic_boards": classic})
                pictures.add(page.image)
                rows = page.keyboard.inline_keyboard
                assert page.cache_key and [len(row) for row in rows] == [1, 2, 3, 1]
                assert (
                    rows[0][0].switch_inline_query_current_chat
                    == "#" + locales.msg("nav.query_views") + " "
                )
                assert rows[-1][0].callback_data == "p:back"
                active = [b for b in rows[-2] if b.text.startswith("✓")]
                assert len(active) == 1 and active[0].text[2:] in page.text.splitlines()[0]
                assert active[0].callback_data == ("p:layout.classic" if classic else "p:layout.auto")
    assert len(pictures) == 1
    with Image.open(BytesIO(pictures.pop())) as cover:
        assert cover.format == "JPEG" and cover.size == (1200, 560)
        cover.verify()


@pytest.mark.parametrize("lang", ["ru", "en", "zh"])
async def test_settings_and_cached_invites_follow_only_the_host(sql, lang):
    from app.management import audience

    async def tap(page, *, screen=82):
        chat = NS(id=USERS[0].id, type="private")
        message = NS(message_id=screen, chat=chat)
        c = NS(data="p:" + page, from_user=USERS[0], message=message)
        async with sql.acquire() as conn, conn.transaction():
            return await service.callback(conn, c)

    async def view():
        return dict(await sql.fetchrow("SELECT * FROM profiles WHERE uid=$1", USERS[0].id), lang=lang)

    async def choose(inline, offer, *, join=False):
        async with sql.acquire() as conn, conn.transaction():
            if join:
                await service.invite(conn, inline, offer.id, USERS[1], "two")
            else:
                await service.invite(conn, inline, offer.id, USERS[0])
            return mini.enabled(await db.game_by_id(conn, service.slot(inline)))

    def buttons(page):
        assert page.image.startswith(b"\xff\xd8") and len(page.text.encode("utf-16-le")) <= 2048
        return {b.callback_data: b.text for row in page.keyboard.inline_keyboard for b in row}

    with locales.using(lang):
        await sql.execute(
            """INSERT INTO profiles(uid,name,screen,classic_boards,auto_cards)
            VALUES(101,'Alex',82,false,false),(102,'Alex',83,true,false)"""
        )
        await tap("settings")
        settings = buttons(audience.settings(await view()))
        assert locales.msg("mini.settings.auto") in settings["p:layout"]
        with pytest.raises(Invalid):
            await tap("layout.classic")
        await tap("layout")
        with pytest.raises(Invalid):
            await tap("layout.classic", screen=81)
        choices = buttons(audience.layout(await view()))
        assert choices["p:layout.auto"].startswith("✓") and "p:look.chess" in choices
        previous = await view()
        info, alert = await tap("layout.games")
        assert alert and len(info.encode("utf-16-le")) <= 400
        assert str(len(GAMES)) in info and info == mini.supported_games()
        assert await view() == previous
        with pytest.raises(Invalid):
            await tap("layout.games", screen=81)
        offer = (await service.inline(sql, NS(query="ttt", from_user=USERS[0]), {}))[0]
        assert await choose("before", offer)
        saved, alert = await tap("layout.classic")
        assert not alert and locales.msg("mini.settings.classic") in saved
        assert buttons(audience.layout(await view()))["p:layout.classic"].startswith("✓")
        assert await choose("before", offer, join=True)
        assert not await choose("classic", offer)
        assert not await choose("late", offer, join=True)
        forced = (await service.inline(sql, NS(query="mini four", from_user=USERS[0]), {}))[0]
        assert not await choose("forced", forced, join=True)
        async with sql.acquire() as conn:
            await db.setup(conn)
        assert (await view())["classic_boards"]
        await tap("layout.mini")
        assert not await choose("classic", offer, join=True)
        assert await choose("new", offer, join=True)
        assert await sql.fetchval("SELECT classic_boards FROM profiles WHERE uid=102")
        await tap("settings")
        assert (await view())["page"] == "settings"


@pytest.mark.parametrize("key", sorted(mini.GAMES))
async def test_single_illustrated_edit_and_plain_emoji_fallback(key):
    from PIL import Image

    from app import studio_emoji
    from app.delivery import emoji_delivery
    from app.graphics import brand

    with Image.open(brand.ART / "mini" / f"{key}.jpg") as cover:
        assert cover.size == (1200, 220) and cover.format == "JPEG"
        cover.verify()
    m = board(key)
    m["names"][0] = "Milo 🎉 <b>"
    bot = AsyncMock()
    rt = Runtime(bot, None, "https://example.invalid", webhook=True)
    rt.mini_covers[mini_photo.band_key(key, "ru")] = "existing_photo"
    rt.uploader.prepare = AsyncMock(return_value="field_photo")
    token = emoji_delivery._installed.set(True)
    try:
        await rt.screen("m:" + m["id"], snapshot=m, defer=True)
    finally:
        emoji_delivery._installed.reset(token)
    bot.edit_message_text.assert_awaited_once()
    bot.edit_message_media.assert_not_awaited()
    request = EditMessageText(**bot.edit_message_text.await_args.kwargs)
    plain = _change(request, False)
    rich = _change(request, True)
    assert plain.rich_message.media == rich.rich_message.media
    (photo,) = plain.rich_message.media
    assert photo.id == "field" and photo.media.media == "field_photo"
    rt.uploader.prepare.assert_awaited_once()
    assert rt.uploader.prepare.await_args.kwargs == {"field": True}
    assert rt.uploader.prepare.await_args.args[0] == mini.render(m, None).image
    img = f'<img src="tg://photo?id={photo.id}"/>'
    expected = mini.render(m, None).text
    if key in mini_photo.BELOW_TITLE:
        assert plain.rich_message.html == expected.replace("</p>", "</p>" + img, 1)
    else:
        assert plain.rich_message.html == img + expected
    assert "<tg-emoji" not in plain.rich_message.html
    assert "Milo 🎉 &lt;b&gt;" in rich.rich_message.html
    assert re.findall(' data="([^"]+)"', plain.rich_message.html) == re.findall(
        ' data="([^"]+)"', rich.rich_message.html
    )
    status = "⏩" if "turn" in m["state"] else "🔒"
    if key in ("dig", "fifth"):
        status = "🤝"
    title_icon = "♞" if key == "chess" else GAMES[key].icon
    for glyph in (title_icon, status, "💡"):
        assert "<tg-emoji " in studio_emoji.html(glyph)
        assert studio_emoji.html(glyph) in rich.rich_message.html
    if key == "cipher":
        assert studio_emoji.html("♻️") in rich.rich_message.html
    if key == "mines":
        assert 'style="link"' not in rich.rich_message.html and "c35" not in rich.rich_message.html
    assert all(not b.icon_custom_emoji_id for b in plain.reply_markup.inline_keyboard[-1])
    assert all(b.icon_custom_emoji_id for b in rich.reply_markup.inline_keyboard[-1][-2:])


@pytest.mark.parametrize("rich_rejected", [False, True])
async def test_expired_media_does_not_take_away_a_turn(rich_rejected):
    from app.delivery import mini_covers

    bot = AsyncMock()
    rt = Runtime(bot, None, "https://example.invalid", webhook=True)
    m = board("ttt")
    rt.mini_covers.update({"strip:ttt:ru": "stale", "strip:ttt:zh": "good"})
    rt.uploader.cache.update({b"other": (50, "good"), b"expired": (62, "stale")})
    rt.uploader.prepare = AsyncMock(side_effect=["stale", "replacement"])
    error = TelegramBadRequest(method=EditMessageText(text="x"), message="file reference expired")
    invalid = TelegramBadRequest(method=EditMessageText(text="x"), message="unsupported rich block")
    bot.edit_message_text.side_effect = [error, invalid, True] if rich_rejected else [error, True]
    await rt.screen("m:" + m["id"], snapshot=m)
    attempts = bot.edit_message_text.await_args_list
    assert len(attempts) == (3 if rich_rejected else 2)
    assert attempts[0].kwargs["rich_message"].media
    assert attempts[1].kwargs["rich_message"].media[0].media.media == "replacement"
    assert attempts[1].kwargs["rich_message"].html.endswith(mini.render(m, None).text)
    assert rt.mini_covers == {"strip:ttt:ru": "stale", "strip:ttt:zh": "good"}
    assert list(rt.uploader.cache) == [b"other"] and not rt.uploader.paused_until
    if rich_rejected:
        assert attempts[-1].kwargs["rich_message"] is None
        assert attempts[-1].kwargs["text"] == mini.render(m, None, fallback=True).text
    rt.mini_covers["strip:ttt:ru"] = "new"
    mini_covers.forget(rt, "strip:ttt:ru", "stale")
    assert rt.mini_covers["strip:ttt:ru"] == "new"


async def test_illustrations_are_prepared_once_and_missing_files_are_retried():
    from app.delivery import mini_covers

    rt = Runtime(AsyncMock(), None, "https://example.invalid", webhook=True)
    sent = []
    rt.uploader.prepare = AsyncMock(side_effect=["ready", None, "retried"])
    art = {"ttt": b"one", "mines": b"two"}
    for _ in range(3):
        await mini_covers.prime(rt, art, lambda *args: sent.append(args))
    assert rt.uploader.prepare.await_count == 3
    assert sent == [("mini_cover", "ttt", "ready"), ("mini_cover", "mines", "retried")]
    assert rt.mini_covers == {"ttt": "ready", "mines": "retried"}


async def test_cold_headers_are_paced_and_pause_without_blocking_moves(monkeypatch):
    from app.delivery import mini_covers

    rt = Runtime(AsyncMock(), None, "https://example.invalid", webhook=True)
    art = {str(i): bytes([i]) for i in range(7)}
    rt.mini_covers["0"] = "cached"
    calls = []
    monkeypatch.setattr(mini_covers, "HEADER_INTERVAL", 0.04)

    async def prepare(jpeg, *, cover):
        assert cover
        calls.append((jpeg[0], mini_covers.time.monotonic()))
        if jpeg == bytes([4]):
            rt.uploader.paused_until = calls[-1][1] + 60
        return str(jpeg[0])

    rt.uploader.prepare = prepare
    await mini_covers.prime(rt, art)
    assert [k for k, _ in calls] == [1, 2, 3, 4]
    assert calls[2][1] - calls[0][1] >= 0.035
    rt.uploader.paused_until = 0
    await mini_covers.prime(rt, art)
    assert [k for k, _ in calls] == list(range(1, 7))
    assert rt.mini_covers["0"] == "cached"


async def test_mini_cover_worker_wakes_on_connect_partial_failure_and_rejection(monkeypatch):
    from app.delivery import mini_covers

    rt = Runtime(AsyncMock(), None, "https://example.invalid", webhook=True)
    monkeypatch.setattr(mini_covers, "SESSION", Path(__file__))
    monkeypatch.setattr(mini_covers, "RETRY_DELAY", 0.01)
    monkeypatch.setattr(mini_covers, "HEADER_INTERVAL", 0.0)
    headers = mini_covers.strips()
    names = {value: key for key, value in headers.items()}
    covers = headers.keys()
    events = asyncio.Queue()
    attempts = Counter()
    active = peak = 0

    async def prepare(jpeg, *, cover):
        nonlocal active, peak
        assert cover and rt.uploader.connected.is_set()
        key = names[jpeg]
        attempts[key] += 1
        active += 1
        peak = max(active, peak)
        await asyncio.sleep(0)
        active -= 1
        if key == "strip:four:ru" and attempts[key] == 1:
            return None
        return f"{key}-{attempts[key]}"

    rt.uploader.prepare = prepare
    worker = asyncio.create_task(mini_covers.maintain(rt, lambda *event: events.put_nowait(event)))
    try:
        await asyncio.sleep(0)
        assert not attempts
        rt.uploader.connected.set()
        async with asyncio.timeout(2):
            assert {(await events.get())[1] for _ in covers} == covers
            assert attempts == Counter(covers) + Counter({"strip:four:ru": 1})
            assert peak == 2
            mini_covers.forget(rt, "strip:ttt:ru", "old")
            assert not rt.mini_refresh.is_set()
            mini_covers.forget(rt, "strip:ttt:ru", "strip:ttt:ru-1")
            assert await events.get() == ("mini_cover", "strip:ttt:ru", "strip:ttt:ru-2")
            assert attempts == Counter(covers) + Counter({"strip:four:ru": 1, "strip:ttt:ru": 1})
    finally:
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)
