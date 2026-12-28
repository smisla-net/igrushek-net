"""Offline board UX checks. Exercise the real captions and native button contracts."""

import json
from copy import deepcopy
from random import Random

import pytest

from app.games import arcade, boards
from app.games.arcade import MERGE, PIPES, SLIDE, SNAKE, SUDOKU
from app.games.arcade import personal as arcade_help
from app.games.boards import BOXES, CHESS, DRAUGHTS, ECHO, FOUR, GOMOKU, MISERE, REVERSI, TTT
from app.games.boards import personal as board_help
from app.games.boards.draughts import NAMES
from app.play.players import Players, public_rules

GAMES = [*boards.GAMES, *arcade.GAMES]
PAIR = Players(["Алёна", "Илья"], ("🐱", "🐼"))


def _hint(g, s, player):
    module = board_help if g.key in board_help.KEYS else arcade_help
    return PAIR.translate(module.hint(g, s, player))


def _moves(g, s, *commands):
    for command in commands:
        available = {a for row in g.view(s).rows for _, a in row if a != "-"}
        assert command in available
        g.play(s, s["turn"], command)


def _units(s):
    return len(s.encode("utf-16-le")) // 2


@pytest.mark.parametrize("game", GAMES, ids=lambda g: g.key)
def test_every_stage_has_a_public_card_and_two_private_perspectives(game):
    rng = Random(game.key)
    state = game.new()
    assert _units(public_rules(game.rules)) <= 190
    assert _units(PAIR.translate(game.rules)) <= 190
    clicks = 0
    if game is CHESS:
        # Keep the UI walk fast and reproducible while visiting selections and checkmate.
        mate = iter(["sf2", "mf2f3", "se7", "me7e5", "sg2", "mg2g4", "sd8", "md8h4"])
    while "result" not in state:
        before = json.loads(json.dumps(state))
        view = PAIR.decorate(game.view(state))
        assert view.status and _units(view.status) <= 180
        assert all("①" not in line and "②" not in line for line in view.lines)
        actor = state["turn"]
        own, other = (_hint(game, state, p) for p in (actor, 1 - actor))
        assert own != other
        assert all(0 < _units(s) <= 180 for s in (own, other))
        assert "В свой ход" not in own
        assert before == state
        legal = [a for row in view.rows for _, a in row if a not in ("-", "cancel")]
        assert legal and len(set(legal)) == len(legal)
        action = next(mate) if game is CHESS else rng.choice(legal)
        assert action in legal
        game.play(state, actor, action)
        clicks += 1
        assert clicks < 3000
    final = PAIR.decorate(game.view(state))
    assert not final.rows and final.status and final.lines and final.grid
    assert not any(word in final.status for word in ["Нажми", "Выбери", "Твой ход"])


def _finish(game, sequence):
    s = game.new()
    _moves(game, s, *sequence.split())
    assert "result" in s
    return s, game.view(s)


def test_crossed_wins_and_long_lines_highlight_all_winning_marks():
    _, v = _finish(TTT, "a1 b1 c3 c2 a3 a2 c1 b3 b2")
    assert sum(cell == "🟩❌" for row in v.grid for cell in row) == 5
    _, v = _finish(GOMOKU, "a1 h8 b1 h7 c1 h6 e1 g8 f1 f8 d1")
    assert v.grid[-1][:6] == ["🟩❌"] * 6 and "6 в ряд" in v.status
    _, v = _finish(FOUR, "1 7 2 7 3 7 4")
    assert v.grid[-1][:4] == ["🟩🔴"] * 4


def test_misere_highlights_loss_and_draw_does_not_highlight_anything():
    s, v = _finish(MISERE, "a3 a2 b3 b2 c3")
    assert s["result"] == 1
    assert v.grid[0] == ["🟧❌"] * 3 and "проигр" in v.status
    _, v = _finish(MISERE, "a1 b1 c1 c2 b2 a3 a2 c3 b3")
    assert not any(cell.startswith(("🟧", "🟩")) for row in v.grid for cell in row)


def test_echo_fade_marker_follows_the_fifo_of_the_current_player_only():
    s = ECHO.new()
    _moves(ECHO, s, "a1", "b1", "b2", "c3", "c2", "a3")
    first = ECHO.view(s)
    assert first.grid[-1][0] == "🟨❌" and first.rows[-1][0] == ("×", "-")
    assert "a1" in first.status
    _moves(ECHO, s, "b3")
    second = ECHO.view(s)
    assert second.grid[-1][0] == "·" and second.rows[-1][0] == ("·", "a1")
    assert second.grid[-1][1] == "🟨⭕" and second.rows[-1][1] == ("○", "-")
    assert "b1" in second.status


def test_promotion_preview_does_not_commit_or_erase_the_captured_piece():
    s = CHESS.new() | {"base": "4k2r/6P1/8/8/8/8/8/4K3 w - - 0 32"}
    original = deepcopy(s)
    _moves(CHESS, s, "sg7", "mg7h8")
    v = CHESS.view(s)
    assert v.grid[0][7] == "🟩♜" and v.grid[1][6] == "🟦♙"
    assert "h8" in v.status and "h8" in _hint(CHESS, s, 0)
    _moves(CHESS, s, "cancel")
    assert original == s


def test_en_passant_target_is_visible_on_board_and_button():
    s = CHESS.new()
    _moves(CHESS, s, "se2", "me2e4", "sa7", "ma7a6", "se4", "me4e5", "sd7", "md7d5", "se5")
    v = CHESS.view(s)
    assert v.grid[2][3] == "🟩🎯" and v.rows[2][3] == ("🎯", "me5d6")
    assert v.grid[2][4] == "🟩" and v.rows[2][4] == ("🟢", "me5e6")
    _moves(CHESS, s, "cancel")
    assert CHESS.view(s).grid[2][3] == ""


def test_checkers_captured_mark_blocks_another_jump_and_has_a_caption():
    s = DRAUGHTS.new()
    s["board"] = ["."] * 64
    for name, code in [("b2", "w"), ("c3", "b"), ("e5", "b")]:
        s["board"][NAMES[name]] = code
    _moves(DRAUGHTS, s, "sb2", "mb2d4")
    v = DRAUGHTS.view(s)
    assert v.grid[5][2] == "×" and "×" in v.status
    assert "×" in _hint(DRAUGHTS, s, 0)
    assert "c3" not in _hint(DRAUGHTS, s, 1)


def test_reversi_available_buttons_match_board_colors():
    s = REVERSI.new()
    for _ in range(8):
        v = REVERSI.view(s)
        available = []
        for row, buttons in zip(v.grid, v.rows, strict=True):
            for cell, (label, action) in zip(row, buttons, strict=True):
                if action != "-":
                    assert label == cell == "🟢"
                    available.append(action)
                else:
                    assert cell != "🟢"
        _moves(REVERSI, s, available[0])


def test_double_box_turn_explains_why_same_player_is_still_active():
    s = BOXES.new()
    _moves(BOXES, s, "h00", "h10", "v00", "h01", "h11", "v02", "v01")
    assert "Два квадрата" in BOXES.view(s).status and "Ещё ход" in _hint(BOXES, s, 0)
    assert s["turn"] == 0 and "Ещё ход" not in _hint(BOXES, s, 1)


@pytest.mark.parametrize("correct", [False, True])
def test_sudoku_feedback_highlights_one_open_answer_without_solution_access(correct):
    s = SUDOKU.new()
    pos = s["board"].index(0)
    expected = s["solution"][pos]
    digit = expected if correct else expected % 4 + 1
    _moves(SUDOKU, s, f"s{pos}", f"d{pos}x{digit}")
    public = deepcopy(s)
    del public["solution"]
    v = SUDOKU.view(public)
    color = "🟩" if correct else "🟧"
    assert v.grid[pos // 4][pos % 4] == color + str(expected)
    assert color in v.lines[-1]
    next_pos = s["board"].index(0)
    _moves(SUDOKU, public, f"s{next_pos}")
    assert SUDOKU.view(public).grid[next_pos // 4][next_pos % 4] == "🟦"
    del public["feedback"]
    assert SUDOKU.view(public).grid[pos // 4][pos % 4][-1] == str(expected)


def test_pipe_reaching_goal_with_a_dry_loop_is_not_a_win():
    s = {
        "turn": 0,
        "source": 0,
        "sink": 3,
        "remaining": 5,
        "board": [2, 5, 10, 8, 6, 10, 10, 12, 5, 6, 12, 5, 3, 9, 3, 9],
    }
    _moves(PIPES, s, "r1")
    assert "result" not in s
    assert "сухая" in PIPES.view(s).status
    for p in (0, 1):
        assert "сухой" in _hint(PIPES, s, p)


def test_last_slide_move_no_longer_prompts_waiting_teammate_to_press():
    s = SLIDE.new() | {"remaining": 1, "board": [1, 2, 3, 4, 5, 6, 7, 0, 8]}
    assert "Последний ход" in SLIDE.view(s).status
    assert "нажми" not in _hint(SLIDE, s, 1).lower()
    _moves(SLIDE, s, "n8")
    assert s["result"] == 3


def test_snake_body_matches_head_and_merge_preserves_selected_numbers():
    s = SNAKE.new()
    assert SNAKE.view(s).grid[3][5:] == ["🟠", "🟧"]
    s = MERGE.new()
    value = s["board"][1]
    assert "Вариантов слияния" in MERGE.view(s).lines[1]
    _moves(MERGE, s, "s1")
    assert MERGE.view(s).rows[0][1:3] == [(f"🔵 {value}", "-"), (f"🟢 {value}", "m1x2")]
    targets = sum(a.startswith("m1x") for row in MERGE.view(s).rows for _, a in row)
    assert MERGE.view(s).lines[1] == f"{value} + {value} = {value * 2}   ·   Вариантов {targets}"


def test_boxes_grid_marks_the_same_free_edges_as_the_keyboard():
    state = BOXES.new()
    for action in ("h00", "v00", "v01", "h10"):
        view = BOXES.view(state)
        for cells, buttons in zip(view.grid, view.rows, strict=True):
            for token, (label, key) in zip(cells, buttons, strict=True):
                assert (token == "+") == (label == "+") == (key != "-")
        _moves(BOXES, state, action)
    grid = BOXES.view(state).grid
    assert grid[0][:3] == ["•", "━", "•"]
    assert grid[1][:3] == ["┃", "②", "┃"]


@pytest.mark.parametrize("key", ["draughts", "giveaway", "pool"])
def test_checkers_final_names_the_side_that_ran_out_of_pieces(key):
    game = next(g for g in GAMES if g.key == key)
    s = game.new()
    s["board"] = ["."] * 64
    first, second = ("b", "w") if key == "pool" else ("w", "b")
    s["board"][NAMES["b2"]] = first
    s["board"][NAMES["c3"]] = second
    _moves(game, s, "sb2", "mb2d4")
    status = game.view(s).status
    assert ("У белых" if key == "pool" else "У чёрных") in status
    assert "не осталось шашек" in status
    assert ("В поддавках это победа" in status) == (key == "giveaway")
    assert s["result"] == int(key == "giveaway")
