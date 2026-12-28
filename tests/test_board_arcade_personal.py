"""Personal board captions across turns, intermediate selections and hidden answers."""

import json
from copy import deepcopy
from random import Random

import pytest

from app.games import arcade, boards
from app.games.arcade import personal as puzzles
from app.games.boards import personal as desk
from app.games.boards.draughts import NAMES

ALL = {g.key: g for g in [*arcade.GAMES, *boards.GAMES]}


def _hint(key, state, seat):
    module = puzzles if key in puzzles.KEYS else desk
    return module.hint(ALL[key], state, seat)


def _step(key, s, *moves):
    for move in moves:
        ALL[key].play(s, s["turn"], move)


def test_all_games_have_one_personal_caption():
    assert isinstance(puzzles.KEYS, frozenset) and isinstance(desk.KEYS, frozenset)
    assert puzzles.KEYS == {g.key for g in arcade.GAMES}
    assert desk.KEYS == {g.key for g in boards.GAMES}
    assert desk.KEYS.isdisjoint(puzzles.KEYS)


@pytest.mark.parametrize("key", ALL)
def test_two_different_seats_and_no_mutation_across_turns(key):
    rng = Random(726)
    game = ALL[key]
    s = game.new()
    seen = set()
    for _ in range(36):
        if "result" in s:
            break
        seen.add(s["turn"])
        before = json.loads(json.dumps(s))
        captions = [_hint(key, s, p) for p in (0, 1)]
        assert captions[0] != captions[1]
        for text in captions:
            assert 0 < len(text.encode("utf-16-le")) <= 360
            assert not set("<>—–").intersection(text)
        assert "В свой ход" not in captions[s["turn"]]
        if not s.get("passed"):
            assert "В свой ход" in captions[1 - s["turn"]]
        assert before == s
        actions = [a for row in game.view(s).rows for _, a in row if a not in ("-", "cancel")]
        _step(key, s, rng.choice(actions))
    assert seen == {0, 1}


@pytest.mark.parametrize("key,limit", [("ttt", 3), ("tttfour", 4), ("tttfive", 4), ("gomoku", 5)])
def test_marks_and_target_are_per_game_and_per_seat(key, limit):
    s = ALL[key].new()
    _step(key, s, "a1")
    assert "❌" in _hint(key, s, 0) and "⭕" in _hint(key, s, 1)
    assert all(f"{limit} в ряд" in _hint(key, s, p) for p in (0, 1))


def test_wrong_way_and_disappearing_marks():
    s = ALL["misere"].new()
    assert "Не ставь три" in _hint("misere", s, 1)
    s = ALL["echo"].new()
    _step("echo", s, "a1", "b1", "b2", "c3", "c2", "a3")
    for p, cell in enumerate(("a1", "b1")):
        assert cell in _hint("echo", s, p)
        assert cell not in _hint("echo", s, 1 - p)


def test_chess_turns_selection_checks_and_promotions():
    s = ALL["chess"].new()
    assert "внизу" in _hint("chess", s, 0) and "e1" in _hint("chess", s, 0)
    assert "вверху" in _hint("chess", s, 1) and "e8" in _hint("chess", s, 1)
    _step("chess", s, "se2")
    assert "e2" in _hint("chess", s, 0) and "e2" not in _hint("chess", s, 1)
    _step("chess", s, "me2e4", "sd7", "md7d5", "sf1", "mf1b5")
    assert "Шах!" in _hint("chess", s, 1) and "Шах!" not in _hint("chess", s, 0)
    promote = ALL["chess"].new() | {"base": "4k2r/6P1/8/8/8/8/8/4K3 w - - 0 32"}
    _step("chess", promote, "sg7", "mg7h8")
    assert "пешка на h8" in _hint("chess", promote, 0)
    assert "пешка на h8" not in _hint("chess", promote, 1)


@pytest.mark.parametrize("key", ["draughts", "pool", "giveaway"])
def test_checkers_colours_and_mid_jump(key):
    s = ALL[key].new()
    my_color, their_color = ("⚫", "⚪") if key == "pool" else ("⚪", "⚫")
    assert my_color + " снизу" in _hint(key, s, 0)
    assert their_color + " сверху" in _hint(key, s, 1)
    assert ("Отдай" in _hint(key, s, 0)) == (key == "giveaway")
    s["board"] = ["."] * 64
    for pos, owner in [("b2", 0), ("c3", 1), ("e5", 1)]:
        s["board"][NAMES[pos]] = s["colors"][owner]
    assert "Бить обязательно" in _hint(key, s, 0)
    _step(key, s, "sb2", "mb2d4")
    assert "Продолжай бить с d4" in _hint(key, s, 0)
    waiting = _hint(key, s, 1)
    assert "e5" in waiting and "c3" not in waiting and "Продолжай" not in waiting


def test_tallies_for_boxes_and_reversi_pass():
    s = ALL["boxes"].new()
    _step("boxes", s, "h00", "v00", "v01", "h10")
    assert "1 из 9" in _hint("boxes", s, 1) and "Ещё ход" in _hint("boxes", s, 1)
    assert "0 из 9" in _hint("boxes", s, 0) and "Ещё ход" not in _hint("boxes", s, 0)
    s = ALL["reversi"].new()
    s["passed"] = True
    assert "нет хода" in _hint("reversi", s, 1)
    assert "🟢" in _hint("reversi", s, 0)


def test_sudoku_does_not_read_the_solution_or_share_personal_controls():
    s = ALL["sudoku"].new()
    i = s["board"].index(0)
    _step("sudoku", s, f"s{i}")
    public = deepcopy(s)
    del public["solution"]
    for p in (0, 1):
        assert _hint("sudoku", s, p) == _hint("sudoku", public, p)
    assert "🔵" in _hint("sudoku", s, 0) and "🔵" not in _hint("sudoku", s, 1)
    _step("sudoku", s, f"d{i}x{s['solution'][i] % 4 + 1}")
    assert "-1" in _hint("sudoku", s, 0) and "-1" not in _hint("sudoku", s, 1)


def test_merge_private_selection_and_score():
    s = ALL["merge"].new()
    amount = 2 * s["board"][1]
    _step("merge", s, "s1")
    assert f"+{amount}" in _hint("merge", s, 0)
    assert "Выбрано" not in _hint("merge", s, 1)
    _step("merge", s, "m1x2")
    assert f"очки · {amount}" in _hint("merge", s, 0)
    assert "очки · 0" in _hint("merge", s, 1)


def test_snake_location_and_growth_without_future_apple_data():
    s = ALL["snake"].new()
    s["apples"] = [23, 25]
    assert "ряд 4, столбец 2" in _hint("snake", s, 0)
    assert "ряд 4, столбец 6" in _hint("snake", s, 1)
    _step("snake", s, "right")
    del s["order"]
    assert "столбец 3" in _hint("snake", s, 0)
    assert "Яблок 1 из 4" in _hint("snake", s, 0)
    assert "Яблок 0 из 4" in _hint("snake", s, 1)


def test_shared_puzzle_progress_follows_the_board_and_common_budget():
    s = ALL["slide"].new() | {"board": [1, 2, 3, 4, 5, 6, 0, 7, 8], "remaining": 5}
    assert "6 из 8" in _hint("slide", s, 0)
    _step("slide", s, "n7")
    for seat in (0, 1):
        assert "7 из 8" in _hint("slide", s, seat)
        assert "осталось 4" in _hint("slide", s, seat)
    pipes = ALL["pipes"].new()
    wet = sum(cell.startswith("🟦") for row in ALL["pipes"].view(pipes).grid for cell in row)
    for seat in (0, 1):
        text = _hint("pipes", pipes, seat)
        assert f"{wet} из 16" in text and f"осталось {pipes['remaining']}" in text


def test_four_colours_and_legacy_checker_seats():
    s = ALL["four"].new()
    _step("four", s, "1")
    assert "🔴" in _hint("four", s, 0) and "на поле 1" in _hint("four", s, 0)
    assert "🟡" in _hint("four", s, 1) and "на поле 0" in _hint("four", s, 1)
    s = ALL["draughts"].new()
    del s["colors"]
    assert "⚪ снизу" in _hint("draughts", s, 0)
    assert "⚫ сверху" in _hint("draughts", s, 1)
