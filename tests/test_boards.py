"""Public contract and full games played through the same actions as the keyboard."""

import json
import re
from copy import deepcopy

import pytest

from app.games.boards import GAMES
from app.model import Game, Invalid

GAMES_BY_KEY = {game.key: game for game in GAMES}


def available(game, state):
    return [action for row in game.view(state).rows for _, action in row if action != "-"]


def reject(game, state, action, player=None):
    before = deepcopy(state)
    with pytest.raises(Invalid, match="[а-яА-Я]"):
        game.play(state, state["turn"] if player is None else player, action)
    assert state == before


def run_game(key, steps):
    game = GAMES_BY_KEY[key]
    state = game.new()
    for step in steps:
        assert step in available(game, state)
        game.play(state, state["turn"], step)
        state = json.loads(json.dumps(state))
    return state


def test_registry():
    assert len(GAMES_BY_KEY) == len(GAMES)
    assert {
        "ttt",
        "tttfive",
        "echo",
        "misere",
        "four",
        "reversi",
        "boxes",
        "chess",
        "draughts",
        "giveaway",
    } <= GAMES_BY_KEY.keys()


@pytest.mark.parametrize("game", GAMES, ids=lambda game: game.key)
def test_contract(game: Game):
    assert re.fullmatch("[a-z]{1,10}", game.key)
    assert game.category == "board"
    assert 0 < len(game.summary) <= 70
    assert 0 < len(game.rules) <= 450
    state = game.new()
    assert state["turn"] == 0 and "result" not in state
    original = deepcopy(state)
    view = game.view(state)
    assert view == game.view(state)
    assert view.status and 1 <= len(view.lines) <= 4 and view.grid
    assert all(len(row) == len(view.grid[0]) for row in view.grid)
    assert all(1 <= len(row) <= 8 for row in view.rows)
    assert 1 <= sum(map(len, view.rows)) <= 80
    for row in view.rows:
        for label, action in row:
            assert label and 0 < len(action.encode("ascii")) <= 20
    assert state == original
    actions = available(game, state)
    assert actions and len(set(actions)) == len(actions)
    for action in ("", "-", "?", "text:сдаться", "0", "a0", "i8", "а1", "-1", "9" * 5000):
        reject(game, state, action)
    reject(game, state, actions[0], player=1)
    for action in actions:
        copy = deepcopy(state)
        game.play(copy, 0, action)
        assert copy != state and json.loads(json.dumps(copy)) == copy
    game.play(state, 0, actions[-1])
    assert game.new() == original


@pytest.mark.parametrize(
    "key,steps,winner",
    [
        ("ttt", "a3 a2 b3 b2 c3", 0),
        ("ttt", "a3 b3 a2 b2 c1 b1", 1),
        ("ttt", "a3 c3 b2 a2 c1", 0),
        ("ttt", "a1 a3 b2 b3 c3", 0),
        ("ttt", "a3 b3 c3 b2 a2 c2 b1 a1 c1", 2),
        ("misere", "a3 a2 b3 b2 c3", 1),
        ("misere", "a3 b3 c3 b2 a2 c2 b1 a1 c1", 2),
        ("tttfive", "a2 c3 b2 a1 d2 e5 c2", 0),
        ("tttfive", "e5 b1 d4 d5 b2 e4 c3", 0),
        ("tttfive", "e5 a1 d4 d5 b2 e4 c3", 0),
        ("tttfive", "a1 a2 b2 a3 d4 e5 c3", 0),
        ("tttfive", "b5 a3 c4 a2 d3 b2 e2", 0),
        ("tttfive", "e2 a1 d3 b1 b5 c1 c4", 0),
        ("tttfive", "a2 b1 b3 c2 c4 d3 d5", 0),
        ("echo", "a3 b3 c3 b2 a1 c1 b1 a3", 1),
    ],
)
def test_lines(key, steps, winner):
    game = GAMES_BY_KEY[key]
    state = run_game(key, steps.split())
    assert state["result"] == winner
    assert not available(game, state)
    reject(game, state, "a1")


def test_five_no_wrap_or_gaps():
    state = run_game("tttfive", ["d5", "b2", "e5", "c2", "a4", "d2", "b4", "a1", "d4"])
    assert "result" not in state


def test_echo_oldest_removed_before_win_and_occupied_is_illegal():
    game = GAMES_BY_KEY["echo"]
    state = run_game("echo", ["a3", "b3", "c3", "b2", "a1", "c1"])
    reject(game, state, "a3")
    game.play(state, 0, "a2")
    assert "result" not in state
    assert "a3" in available(game, state)
    assert "a2" not in available(game, state)


@pytest.mark.parametrize(
    "steps,winner",
    [
        ("1212121", 0),
        ("1122334", 0),
        ("71726354", 1),
        ("12234334454", 0),
        ("76654554434", 0),
        ("1" + "3" * 6 + "4" * 6 + "7" * 6 + "1" * 5 + "2" * 6 + "5" * 6 + "6" * 6, 2),
    ],
)
def test_four(steps, winner):
    game = GAMES_BY_KEY["four"]
    state = run_game("four", steps)
    assert state["result"] == winner
    assert not available(game, state)
    reject(game, state, "2")


def test_four_full_column():
    game = GAMES_BY_KEY["four"]
    state = run_game("four", "333333")
    assert all(row[2] for row in game.view(state).grid)
    assert "3" not in available(game, state)
    reject(game, state, "3")
    reject(game, state, "8")


def test_reversi_opening():
    game = GAMES_BY_KEY["reversi"]
    state = game.new()
    assert set(available(game, state)) == {"d3", "c4", "f5", "e6"}
    reject(game, state, "a1")
    reject(game, state, "d4")
    game.play(state, 0, "d3")
    grid = game.view(state).grid
    assert grid[5][3] == grid[4][3] == grid[3][3] == "⚫"
    assert set(available(game, state)) == {"c3", "c5", "e3"}
    reject(game, state, "d3")


def test_reversi_flips_all_directions_and_stops_before_full():
    game = GAMES_BY_KEY["reversi"]
    state = game.new()
    board = state["board"] = [-1] * 64
    for stride in (-9, -8, -7, -1, 1, 7, 8, 9):
        board[27 + stride] = 1
        board[27 + 2 * stride] = 0
    game.play(state, 0, "d5")
    assert board.count(0) == 17
    assert state["result"] == 0
    assert "не осталось белых фишек" in game.view(state).status
    assert not available(game, state)
    reject(game, state, "a1")


def test_reversi_automatic_pass():
    game = GAMES_BY_KEY["reversi"]
    state = game.new()
    # Black can take both white discs in a row. White cannot outflank anything.
    state["board"] = [0, 1, -1, -1, -1, -1, 1, 0] + [-1] * 56
    game.play(state, 0, "c8")
    assert state["turn"] == 0 and available(game, state) == ["f8"]
    assert "пропуск" in game.view(state).status.lower()
    reject(game, state, "f8", 1)
    game.play(state, 0, "f8")
    assert state["result"] == 0


def test_boxes_double_completion_and_extra_turn():
    game = GAMES_BY_KEY["boxes"]
    state = run_game("boxes", ["h00", "h01", "h10", "h11", "v00", "v02"])
    assert state["turn"] == 0
    reject(game, state, "h00")
    reject(game, state, "v30")
    game.play(state, 0, "v01")
    assert state["turn"] == 0
    assert game.view(state).grid[1][1:4:2] == ["①", "①"]
    reject(game, state, "h02", player=1)


def test_boxes_real_game():
    game = GAMES_BY_KEY["boxes"]
    steps = [f"h{r}{c}" for r in range(4) for c in range(3)]
    steps += [f"v{r}{c}" for r in range(3) for c in range(4)]
    state = run_game("boxes", steps)
    assert state["result"] == 1
    grid = game.view(state).grid
    assert [grid[r][1] for r in (1, 3, 5)] == ["②", "①", "②"]
    assert not available(game, state)
    reject(game, state, "v23")


@pytest.mark.parametrize("game", GAMES, ids=lambda game: game.key)
def test_resignation_is_external_and_can_interrupt_selection(game):
    state = game.new()
    game.play(state, 0, available(game, state)[0])
    state.update(result=1, _retired=0)
    view = game.view(state)
    assert not view.rows and "сдался" in view.status
    assert view.grid and view.lines
    reject(game, state, "cancel")


def test_echo_repeated_position():
    cycle = ["a3", "b3", "c3", "a2", "b2", "c2", "b1", "a1"]
    state = run_game("echo", cycle * 2 + cycle[:6])
    assert state["result"] == 2


def test_reversi_full_game():
    steps = (
        "d3 c3 e6 f4 g3 d2 b2 b3 f3 a1 d1 e1 a3 f6 f5 b4 f1 d6 c1 b1 "
        "g7 g5 g6 h8 g4 h5 e3 c2 a5 f2 c7 b5 a4 h4 a2 h7 e2 c6 c4 g1 "
        "a6 b8 h2 a7 b7 h3 f7 a8 g2 h1 h6 f8 c5 e7 b6 d7 d8 c8 e8 g8"
    )
    state = run_game("reversi", steps.split())
    assert state["result"] == 1
    assert state["board"].count(1) == 46


def test_echo_sixty_move_draw_without_repetition():
    steps = (
        "a1 b1 a3 a2 c1 c2 c3 a1 b2 b3 b1 a3 c1 a2 c2 c3 b3 b1 b2 c1 "
        "a1 c2 a3 a2 b3 c3 c1 a1 c2 a3 b2 b1 c3 c1 b3 c2 a1 b2 a2 a3 "
        "c1 b3 c3 b1 a1 a2 c2 b2 a3 c1 c3 b1 a2 b3 a1 a3 b2 c2 c1 c3"
    )
    state = run_game("echo", steps.split())
    assert state["result"] == 2 and state["moves"] == 60
    assert "60" in GAMES_BY_KEY["echo"].view(state).status


@pytest.mark.parametrize(
    "key,size,steps,winner",
    [
        ("tttfour", 4, "a4 a1 b4 b1 c4 c1 d4", 0),
        ("tttfour", 4, "a1 d4 b1 d3 a3 d2 b2 d1", 1),
        ("tttfour", 4, "a4 d4 b3 d3 c2 d2 d1", 0),
        ("tttfour", 4, "a4 c4 b4 d4 c3 a3 d3 b3 a2 c2 b2 d2 c1 a1 d1 b1", 2),
        ("gomoku", 8, "a8 a7 b8 b7 c8 c7 d8 d7 e8", 0),
        ("gomoku", 8, "h1 b3 h2 c4 h3 d5 h4 e6 g6 f7", 1),
        ("gomoku", 8, "a8 a1 b7 b1 d5 c1 e4 d1 c6", 0),
        ("gomoku", 8, "a1 a3 b1 b3 c1 c3 e1 d3 f1 h3 d1", 0),
    ],
)
def test_additional_line_games(key, size, steps, winner):
    game = GAMES_BY_KEY[key]
    state = game.new()
    assert len(available(game, state)) == size**2
    first = steps.split()[0]
    game.play(state, 0, first)
    reject(game, state, first)
    assert len(available(game, state)) == size**2 - 1
    state = run_game(key, steps.split())
    assert state["result"] == winner
    assert not available(game, state)
    reject(game, state, "a1")
