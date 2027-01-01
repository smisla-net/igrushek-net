"""Mini board actions must match the engine at every stage, including special moves."""

import re
from collections import Counter
from copy import deepcopy

import pytest

from app import locales
from app.catalog import GAMES
from app.play import mini_boards, ui
from app.play.mini_page import Page, callback_data
from app.play.players import Players

MATE = ("sf2", "mf2f3", "se7", "me7e5", "sg2", "mg2g4", "sd8", "md8h4")
PAIR = Players(["A", "B"], ("🐻", "🦊"))
PREFIX = "g:abcdefghijkl:12:"


def show(key, state):
    before = deepcopy(state)
    done = "result" in state
    view = ui.board_view(GAMES[key], state, PAIR)
    legal = [] if done else [a for row in view.rows for _, a in row if a != "-"]
    text = []
    for rich in (True, False):
        page = Page({"game": key, "id": "abcdefghijkl", "version": 12}, rich, PAIR)
        mini_boards.render(page, view, state, done)
        screen = page.screen()
        assert screen.image == b""
        visible = re.sub("<[^>]+>", "", screen.text)
        assert len(visible.encode("utf-16-le")) < 2 * 4096
        embedded = re.findall(r' data="([^"]+)"', screen.text)
        outside = [b.callback_data for row in page.keys for b in row if b.callback_data]
        if key == "chess":
            for row in page.keys:
                assert len(row) <= 5
                if len(row) == 5:
                    assert all(len(b.text) <= 4 and re.search(r"[a-h][1-8]$", b.text) for b in row)
            assert not embedded and "<table" not in screen.text
            assert not {"⚪", "⚫", "▪️", "▫️"}.intersection(b.text for row in page.keys for b in row)
        elif rich:
            assert not page.keys
            for row in re.findall("<tg-button-row>(.*?)</tg-button-row>", screen.text):
                assert row.count("<tg-button ") <= 4
        else:
            assert "<tg-button" not in screen.text and "<br>" not in screen.text
            assert all(len(row) <= 8 for row in page.keys)
        data = [callback_data(value) for value in embedded + outside]
        assert all(v.startswith(PREFIX) and len(v.encode()) <= 64 for v in data)
        expected = Counter(legal)
        if not done and key in {"echo", "misere", "tttfour"}:
            # Occupied squares identify the owner without consuming a turn.
            expected.update(f"!piece{owner}" for owner in state["board"] if owner in (0, 1))
        assert Counter(v.removeprefix(PREFIX) for v in data) == expected
        assert state == before
        text.append(screen.text + "".join(b.text for row in page.keys for b in row))
    return legal, text


@pytest.mark.parametrize("key", sorted(mini_boards.GAMES))
@pytest.mark.parametrize("language", ["ru", "en", "zh"])
def test_every_legal_move_in_both_layouts(key, language):
    game = GAMES[key]
    state = game.new()
    with locales.using(language):
        help_text = mini_boards.guide(key)
        assert help_text and all(c not in help_text for c in "<>—")
        for i in range(145):
            actions, displays = show(key, state)
            if "result" in state:
                assert not actions
                if key == "misere":
                    assert all(text.count("🟧") >= 3 for text in displays)
                elif key in ("echo", "tttfour", "tttfive", "gomoku"):
                    assert all(text.count("🟩") >= 3 for text in displays)
                return
            # Choose in engine order. Reversing the display at every turn can
            # otherwise make the two kings repeat the same moves forever.
            action = (
                MATE[i]
                if key == "chess"
                else next(a for row in game.view(state).rows for _, a in row if a != "-")
            )
            assert action in actions
            game.play(state, state["turn"], action)
        pytest.fail("Expected a completed match")


@pytest.mark.parametrize("key", sorted(mini_boards.GAMES))
def test_retirement_never_leaves_live_targets_or_repeats_the_header(key):
    state = GAMES[key].new()
    if key in ("draughts", "pool", "giveaway", "chess"):
        GAMES[key].play(state, 0, "se2" if key == "chess" else "sa3")
    state.update(_retired=0, result=1)
    actions, displays = show(key, state)
    assert not actions
    for text in displays:
        assert not any(glyph in text for glyph in ("🟢", "🔵", "🎯", "🔘", "⏳", "➕"))
        assert locales.msg("ui.resigned", PAIR.label(0)) not in text


def test_chess_promotion_and_cancel_do_not_duplicate_the_grid():
    game = GAMES["chess"]
    s = game.new() | {"base": "4k3/P7/8/8/8/8/8/4K3 w - - 0 1"}
    game.play(s, 0, "sa7")
    game.play(s, 0, "ma7a8")
    choices, screens = show("chess", s)
    assert set(choices) == {"pa7a8" + piece for piece in "qrbn"} | {"cancel"}
    assert all("♕" in text and "a8" in text for text in screens)
    game.play(s, 0, "cancel")
    assert "sa7" in show("chess", s)[0]


@pytest.mark.parametrize("language", ["ru", "en", "zh"])
def test_chess_follows_the_player_and_keeps_final_files_aligned(language):
    game, state = GAMES["chess"], GAMES["chess"].new()
    with locales.using(language):
        for action in MATE:
            if action.startswith("s"):
                assert all(locales.msg("mini.photo.origin") in s for s in show("chess", state)[1])
            game.play(state, state["turn"], action)
        moves, (rich, native) = show("chess", state)
    assert not moves
    assert "<table" not in rich and "♛" not in native
    assert ui.board_view(game, state, PAIR).grid[4][-1] == "♛"
    assert "<tg-button " not in rich


def test_chess_check_and_en_passant():
    game = GAMES["chess"]
    s = game.new() | {"base": "4k3/8/8/8/8/8/4r3/4K3 w - - 0 1"}
    for lang in ("ru", "en", "zh"):
        with locales.using(lang):
            assert all(locales.msg("mini.photo.check") in text for text in show("chess", s)[1])
    s = game.new() | {"base": "4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1"}
    game.play(s, 0, "se5")
    actions, texts = show("chess", s)
    assert "me5d6" in actions and all("× d6" in text for text in texts)


@pytest.mark.parametrize("key", ["draughts", "pool", "giveaway"])
def test_checker_lanes_distinguish_open_squares_from_dark_pieces(key):
    state = GAMES[key].new()
    _, (rich, native) = show(key, state)
    field = re.findall('<td align="center">(.*?)</td>', rich)
    assert len(field) == 8
    assert [cell.strip() for cell in field[3].split(" ")] == ["▫️", "▪️"] * 4
    assert [cell.strip() for cell in field[4].split(" ")] == ["▪️", "▫️"] * 4
    assert "▫️▪️" * 4 + "▪️▫️" * 4 in native


def test_capture_chain_cannot_be_cancelled():
    game = GAMES["draughts"]
    s = game.new()
    s["board"] = ["."] * 64
    s["board"][40], s["board"][33], s["board"][19] = "wbb"
    for lang in ("ru", "en", "zh"):
        with locales.using(lang):
            assert all(locales.msg("mini_boards.forced", "🔘") in t for t in show("draughts", s)[1])
    game.play(s, 0, "sa3")
    game.play(s, 0, "ma3c5")
    actions, texts = show("draughts", s)
    assert actions == ["mc5e7"]
    assert all("❎" in text for text in texts)


def test_last_knight_move_unlocks_a_draw_claim():
    game = GAMES["chess"]
    state = game.new()
    for move in ("sg1", "mg1f3", "sg8", "mg8f6", "sf3", "mf3g1", "sf6", "mf6g8") * 2:
        game.play(state, state["turn"], move)
    assert "claim" in show("chess", state)[0]
    game.play(state, state["turn"], "claim")
    assert not show("chess", state)[0]


def test_automatic_pass_names_the_player_who_skips():
    game = GAMES["reversi"]
    s = game.new()
    s["board"] = [0, 1, -1, -1, -1, -1, 1, 0] + [-1] * 56
    game.play(s, 0, "c8")
    actions, screens = show("reversi", s)
    assert actions == ["f8"]
    assert all(locales.msg("mini_boards.pass", PAIR.icons[1], "⚫") in text for text in screens)


def test_double_box_marks_both_centers_and_keeps_the_turn():
    game = GAMES["boxes"]
    s = game.new()
    for edge in ("h00", "h01", "h10", "h11", "v00", "v02", "v01"):
        game.play(s, s["turn"], edge)
    actions, screens = show("boxes", s)
    assert "v01" not in actions and s["turn"] == 0
    for text in screens:
        assert text.count(PAIR.icons[0]) == 3
        assert locales.msg("mini_boards.extra", 2) in text


def test_echo_warns_before_only_the_oldest_mark_disappears():
    game = GAMES["echo"]
    s = game.new()
    for cell in ("a3", "a2", "b2", "b3", "c3", "a1"):
        game.play(s, s["turn"], cell)
    actions, screens = show("echo", s)
    assert "a3" not in actions
    for text in screens:
        assert locales.msg("mini_boards.fade", "✕") in text
        assert "⏳✕" in text
        assert text.count("⏳") == 2
    game.play(s, 0, "c2")
    assert "a3" in show("echo", s)[0]
