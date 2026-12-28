"""Exercise the board and arcade translators against real, public engine output."""

import re
from random import Random

import pytest

from app.games import arcade, boards
from app.games.arcade import PIPES, SLIDE, SNAKE, SUDOKU
from app.games.arcade import personal as arcade_help
from app.games.boards import BOXES, CHESS, DRAUGHTS, ECHO, GIVEAWAY, POOL, REVERSI
from app.games.boards import personal as board_help
from app.games.boards.chess_game import REASONS
from app.games.boards.draughts import NAMES
from app.locales.boards import COPY, translate
from app.model import Invalid

GAMES = [*boards.GAMES, *arcade.GAMES]
LANGS = ("en", "zh")
RUSSIAN = re.compile("[а-яё]", re.IGNORECASE)
HAN = re.compile("[一-鿿]")


def _units(text):
    return len(text.encode("utf-16-le")) // 2


def _translated(key, text):
    for lang in LANGS:
        result = translate(key, text, lang)
        assert not RUSSIAN.search(result), (key, lang, text)
        if not RUSSIAN.search(text):
            # Symbols, row alignment, coordinates and grid colors must be untouched.
            assert result == text
        else:
            assert result and _units(result) <= 180
            assert bool(HAN.search(result)) == (lang == "zh") or not any(c.isalpha() for c in result)
            assert result.count("\n") == text.count("\n")
            for marker in ("①", "②"):
                assert result.count(marker) == text.count(marker)


def _screen(game, state):
    view = game.view(state)
    for label in {view.status, *view.lines, *(x for row in view.grid for x in row)}:
        _translated(game.key, label)
    for label in {x for row in view.rows for x, _ in row}:
        _translated(game.key, label)
    if "result" not in state:
        help_module = board_help if game.key in board_help.KEYS else arcade_help
        for seat in (0, 1):
            _translated(game.key, help_module.hint(game, state, seat))
    return view


def _play(game, state, *actions):
    for action in actions:
        game.play(state, state["turn"], action)
    return _screen(game, state)


def test_copy_covers_all_titles_and_stays_within_telegram_limits():
    assert set(COPY) == {game.key for game in GAMES}
    for key, card in COPY.items():
        assert set(card) == set(LANGS)
        for lang, (title, summary, rules, example) in card.items():
            for text in (title, summary, rules, example):
                assert text and not RUSSIAN.search(text), key
                assert bool(HAN.search(text)) == (lang == "zh")
            assert _units(summary) <= 70
            for text in (rules, example):
                assert _units(text.replace("①", "🐱").replace("②", "🐻")) <= 190


@pytest.mark.parametrize("game", GAMES, ids=lambda game: game.key)
def test_both_locales_from_opening_to_finish_with_errors_and_resignation(game):
    rng = Random(game.key)
    state = game.new()
    _screen(game, state | {"result": 1, "_retired": 0})
    # Use a short mate to keep the test fast while preserving checks and SAN.
    mate = iter(["sf2", "mf2f3", "se7", "me7e5", "sg2", "mg2g4", "sd8", "md8h4"])
    for _ in range(2000):
        view = _screen(game, state)
        with pytest.raises(Invalid) as error:
            game.play(state, state["turn"], "bad")
        _translated(game.key, str(error.value))
        if "result" in state:
            return
        actions = [a for row in view.rows for _, a in row if a not in ("-", "cancel")]
        action = next(mate) if game is CHESS else rng.choice(actions)
        game.play(state, state["turn"], action)
    pytest.fail(f"{game.key} did not finish")


def test_chess_promotion_and_en_passant_keep_exact_squares_and_markers():
    s = CHESS.new() | {"base": "4k2r/6P1/8/8/8/8/8/4K3 w - - 0 32"}
    view = _play(CHESS, s, "sg7", "mg7h8")
    for lang in LANGS:
        assert "h8" in translate("chess", view.status, lang)
        assert "g7 → h8" in translate("chess", view.lines[-1], lang)
        assert len({translate("chess", t, lang) for t, _ in view.rows[0]}) == 4
    _play(CHESS, s, "pg7h8q")
    s = CHESS.new()
    view = _play(CHESS, s, "se2", "me2e4", "sa7", "ma7a6", "se4", "me4e5", "sd7", "md7d5", "se5")
    for lang, phrase in (("en", "en passant"), ("zh", "吃过路兵")):
        assert phrase in translate("chess", view.lines[-1], lang)
        assert "d6" in translate("chess", view.lines[-1], lang)
        assert "🎯" in translate("chess", view.status, lang)
    _play(CHESS, s, "me5d6")


def test_claim_draw_and_rare_game_endings():
    s = CHESS.new()
    _play(CHESS, s, *(["sg1", "mg1f3", "sg8", "mg8f6", "sf3", "mf3g1", "sf6", "mf6g8"] * 2))
    _play(CHESS, s, "claim")
    assert s["result"] == 2
    for note in [*REASONS.values(), "Правило 50 ходов", "Ход O-O-O+", "Ход Nbd2", "Ход gxh8=Q+"]:
        _translated("chess", note)
    for note in ["Третье повторение", "Сыграно 60 ходов"]:
        _translated("echo", note)
    for note in [
        "5 ходов без изменения сил",
        "15 ходов одними дамками",
        "Лимит преследования дамки",
        "Одинокая дамка на большой дороге",
    ]:
        _translated("draughts", note)
    for note in [
        "Одинокая дамка продержалась 13 ходов",
        "Пять ходов на большой дороге",
        "30 ходов без взятий и превращений",
    ]:
        _translated("pool", note)


@pytest.mark.parametrize("game", [DRAUGHTS, GIVEAWAY, POOL], ids=lambda g: g.key)
def test_checkers_multiple_jumps_and_end_notes(game):
    s = game.new()
    first, second = s["colors"]
    s["board"] = ["."] * 64
    for name, color in (("b2", first.upper()), ("c3", second), ("e5", second)):
        s["board"][NAMES[name]] = color
    _screen(game, s)
    middle = _play(game, s, "sb2", "mb2d4")
    end = _play(game, s, "md4f6")
    for lang in LANGS:
        assert "d4" in translate(game.key, middle.status, lang)
        assert "×" in translate(game.key, middle.status, lang)
        assert ("\n" in translate(game.key, end.status, lang)) == (game is GIVEAWAY)


def test_fading_square_double_box_and_skipped_reversi_turn():
    echo = _play(ECHO, ECHO.new(), "a1", "b1", "b2", "c3", "c2", "a3")
    boxes = _play(BOXES, BOXES.new(), "h00", "h10", "v00", "h01", "h11", "v02", "v01")
    passed = _screen(REVERSI, REVERSI.new() | {"passed": True})
    for lang in LANGS:
        assert "a1" in translate("echo", echo.status, lang)
        assert "+2" in translate("boxes", boxes.status, lang)
        assert "②" in translate("reversi", passed.status, lang)


def test_arcade_last_moves_and_cooperative_finish():
    slide = SLIDE.new() | {"remaining": 1, "board": [1, 2, 3, 4, 5, 6, 7, 0, 8]}
    _screen(SLIDE, slide)
    _play(SLIDE, slide, "n8")
    assert slide["result"] == 3
    _screen(SNAKE, SNAKE.new() | {"remaining": 1})
    # Water reaches the sprout before it reaches all the pipes.
    partial = {
        "turn": 0,
        "source": 0,
        "sink": 3,
        "remaining": 5,
        "board": [2, 10, 10, 8, 6, 10, 10, 12, 5, 6, 12, 5, 3, 9, 3, 9],
    }
    _screen(PIPES, partial)
    full = partial | {
        "sink": 12,
        "remaining": 1,
        "board": [2, 5, 10, 12, 6, 10, 10, 9, 3, 10, 10, 12, 2, 10, 10, 9],
    }
    _screen(PIPES, full)
    _play(PIPES, full, "r1")
    assert full["result"] == 3


@pytest.mark.parametrize("correct", [False, True])
def test_sudoku_feedback_uses_only_the_public_digit_including_older_cards(correct):
    s = SUDOKU.new()
    pos = s["board"].index(0)
    digit = s["solution"][pos]
    guess = digit if correct else digit % 4 + 1
    _play(SUDOKU, s, f"s{pos}", f"d{pos}x{guess}")
    del s["solution"]
    for symbol in ("", "🟩 " if correct else "🟧 "):
        note = "Верно · +1" if correct else f"Ошибка · −1    Верная цифра · {digit}"
        view = _screen(SUDOKU, s | {"last": f"① {symbol}{note}"})
        for lang in LANGS:
            line = translate("sudoku", view.lines[-1], lang)
            assert line.startswith("① " + symbol)
            assert line.endswith("+1" if correct else str(digit))


@pytest.mark.parametrize("lang", LANGS)
def test_unrecognized_or_already_localized_text_passes_through(lang):
    assert translate("unrelated", "Отмена", lang) == "Отмена"
    for source in ("X", "e2e4", "Шах! Никита", "Имя игрока", "Выбрано a91", "① Белые   ② Чёрные\nНикита"):
        assert translate("chess", source, lang) == source
    assert translate("chess", "Отмена", "ru") == "Отмена"
    assert translate("chess", "Отмена", "it") == "Отмена"
