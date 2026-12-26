"""Public Telegram contract and end-to-end games for the two-player puzzles."""

import json
import re
from collections import deque
from copy import deepcopy

import pytest

from app.games.arcade import GAMES
from app.model import Invalid

REGISTRY = {g.key: g for g in GAMES}


def actions(game, state):
    before = deepcopy(state)
    view = game.view(state)
    assert state == before
    assert view.status and 1 <= len(view.lines) <= 4
    assert view.grid and all(len(row) == len(view.grid[0]) for row in view.grid)
    assert all(1 <= len(row) <= 8 for row in view.rows)
    assert sum(map(len, view.rows)) <= 80
    available = []
    for row in view.rows:
        for label, action in row:
            assert label and 0 < len(action.encode("ascii")) <= 20
            if action != "-":
                available.append(action)
    assert len(available) == len(set(available))
    assert bool(available) == ("result" not in state)
    return available


def tap(game, state, action):
    assert action in actions(game, state)
    game.play(state, state["turn"], action)
    assert json.loads(json.dumps(state)) == state


def reject(game, state, action, player=None):
    before = deepcopy(state)
    with pytest.raises(Invalid, match="[А-Яа-я]"):
        game.play(state, state["turn"] if player is None else player, action)
    assert state == before


def test_arcade_keys():
    assert len(GAMES) == 5
    assert set(REGISTRY) == {"slide", "sudoku", "snake", "merge", "pipes"}


@pytest.mark.parametrize("game", GAMES, ids=lambda g: g.key)
def test_arcade_contract(game):
    assert re.fullmatch("[a-z]{1,10}", game.key)
    assert 0 < len(game.summary) <= 70 and 0 < len(game.rules) <= 450
    assert game.category in ("board", "duel", "coop")
    state = game.new()
    assert state["turn"] == 0
    assert "result" not in state and json.loads(json.dumps(state)) == state
    possible = actions(game, state)
    for action in ("", "?", "-", "text:123", "z123", "т", "1" * 5000, "-1"):
        reject(game, state, action)
    reject(game, state, possible[0], 1)
    for action in possible:
        copy = deepcopy(state)
        tap(game, copy, action)
        assert copy != state
    tap(game, state, possible[0])
    state.update(_retired=0, result=4 if game.category == "coop" else 1)
    assert not actions(game, state)
    assert "сдался" in game.view(state).status
    reject(game, state, possible[0])


def slide_solution(board):
    # Independent breadth-first search starting at the presented arrangement.
    start = tuple(board)
    queue = deque([(start, [])])
    seen = {start}
    while queue:
        cells, path = queue.popleft()
        if cells == (1, 2, 3, 4, 5, 6, 7, 8, 0):
            return path
        blank = cells.index(0)
        for i, tile in enumerate(cells):
            if abs(i // 3 - blank // 3) + abs(i % 3 - blank % 3) != 1:
                continue
            child = list(cells)
            child[i], child[blank] = 0, tile
            nxt = tuple(child)
            if nxt not in seen:
                seen.add(nxt)
                queue.append((nxt, [*path, f"n{tile}"]))
    pytest.fail("Impossible slide puzzle")


def test_slide_deals_are_solvable_in_time():
    game = REGISTRY["slide"]
    for _ in range(6):
        state = game.new()
        solution = slide_solution(state["board"])
        assert 9 <= len(solution) <= state["remaining"]
        for i, step in enumerate(solution):
            assert state["turn"] == i % 2
            tap(game, state, step)
        assert state["result"] == 3
        assert not actions(game, state)


def test_slide_diagonal_illegal_and_last_move_priority():
    game = REGISTRY["slide"]
    state = {**game.new(), "board": [1, 2, 3, 4, 5, 6, 7, 0, 8], "remaining": 1}
    reject(game, state, "n4")
    reject(game, state, "n0")
    loss = deepcopy(state)
    tap(game, loss, "n5")
    assert loss["result"] == 4
    tap(game, state, "n8")
    assert state["result"] == 3


def test_pipes_water_must_reach_every_tile():
    game = REGISTRY["pipes"]
    # A single clockwise turn on tile 3 completes the winding path 0..3, 7..4, 8..11, 15..12.
    board = [2, 10, 10, 6, 6, 10, 10, 9, 3, 10, 10, 12, 2, 10, 10, 9]
    state = {**game.new(), "board": board, "source": 0, "sink": 12, "remaining": 1}
    reject(game, state, "r0")
    reject(game, state, "r12")
    reject(game, state, "r16")
    loss = deepcopy(state)
    tap(game, loss, "r1")
    assert loss["result"] == 4
    tap(game, state, "r3")
    assert state["result"] == 3 and not actions(game, state)


def test_pipes_cannot_win_with_detached_loop():
    game = REGISTRY["pipes"]
    # The top row connects the endpoints, but all lower cells are disconnected.
    board = [2, 5, 10, 8, 6, 10, 10, 12, 5, 6, 12, 5, 3, 9, 3, 9]
    state = {**game.new(), "board": board, "source": 0, "sink": 3, "remaining": 1}
    tap(game, state, "r1")
    assert state["result"] == 4


def sudoku_solutions(board):
    if 0 not in board:
        yield board
        return
    i = board.index(0)
    row, col = divmod(i, 4)
    box = (row // 2) * 8 + (col // 2) * 2
    used = set(board[4 * row : 4 * row + 4] + board[col::4])
    used.update(board[box + n] for n in (0, 1, 4, 5))
    for value in {1, 2, 3, 4} - used:
        yield from sudoku_solutions([*board[:i], value, *board[i + 1 :]])


def test_sudoku_puzzle_unique_and_fully_playable():
    game = REGISTRY["sudoku"]
    for _ in range(10):
        state = game.new()
        assert state["board"].count(0) == 10
        assert list(sudoku_solutions(state["board"])) == [state["solution"]]
        for i, value in enumerate(state["solution"]):
            if state["board"][i]:
                reject(game, state, f"s{i}")
                continue
            player = state["turn"]
            tap(game, state, f"s{i}")
            assert state["turn"] == player
            tap(game, state, f"d{i}x{value}")
            assert state["turn"] == 1 - player
        assert state["board"] == state["solution"]
        assert sum(state["scores"]) == 22
        a, b = state["scores"]
        assert state["result"] == (2 if a == b else int(a < b))


def test_sudoku_mistake_passes_turn_and_reveals_one_square():
    game = REGISTRY["sudoku"]
    state = game.new()
    start = deepcopy(state)
    i = state["board"].index(0)
    tap(game, state, f"s{i}")
    assert set(actions(game, state)) == {"cancel", *(f"d{i}x{v}" for v in range(1, 5))}
    reject(game, state, f"d{i}x5")
    reject(game, state, f"d{i + 1}x1")
    reject(game, state, f"d{i}x1", 1)
    tap(game, state, "cancel")
    assert state == start
    tap(game, state, f"s{i}")
    tap(game, state, f"d{i}x{state['solution'][i] % 4 + 1}")
    assert state["scores"] == [-1, 0] and state["turn"] == 1
    assert state["board"][i] == state["solution"][i]
    assert state["board"].count(0) == 9


def test_merge_no_wrap_and_pull_down():
    game = REGISTRY["merge"]
    state = {**game.new(), "board": [0] * 8 + [8, 0, 0, 2, 2, 2, 4, 8]}
    before = deepcopy(state)
    reject(game, state, "s0")
    reject(game, state, "s11")
    reject(game, state, "m12x13")
    tap(game, state, "s12")
    reject(game, state, "m12x11")
    reject(game, state, "m12x14")
    reject(game, state, "m13x12")
    tap(game, state, "cancel")
    assert state == before
    tap(game, state, "s12")
    tap(game, state, "m12x13")
    assert state["board"][8:] == [0, 0, 0, 2, 8, 4, 4, 8]
    assert state["scores"] == [4, 0] and state["turn"] == 1
    tap(game, state, "s13")
    tap(game, state, "m13x14")
    assert state["scores"] == [4, 8]
    tap(game, state, "s15")
    tap(game, state, "m15x14")
    assert state["result"] == 0
    assert state["board"][-4:] == [8, 0, 16, 2]
    assert not actions(game, state)


def test_merge_both_vertical_directions_have_same_gravity():
    game = REGISTRY["merge"]
    state = {**game.new(), "board": [0] * 8 + [4, 0, 0, 0, 4, 0, 0, 0]}
    for a, b in [(8, 12), (12, 8)]:
        copy = deepcopy(state)
        tap(game, copy, f"s{a}")
        tap(game, copy, f"m{a}x{b}")
        assert copy["board"][8] == 0 and copy["board"][12] == 8
        assert copy["result"] == 0 and copy["scores"] == [8, 0]


def test_snake_opening_wall_reverse_and_opponent():
    game = REGISTRY["snake"]
    state = game.new()
    assert set(actions(game, state)) == {"up", "down", "right"}
    reject(game, state, "left")
    tap(game, state, "right")
    reject(game, state, "right")
    tap(game, state, "left")
    tap(game, state, "right")
    reject(game, state, "left")
    state = {**game.new(), "snakes": [[7, 8, 9], [26, 27, 34]]}
    reject(game, state, "left")
    reject(game, state, "right")


def test_snake_pair_of_apples_respawns_away_from_bodies():
    game = REGISTRY["snake"]
    state = {**game.new(), "apples": [23, 25]}
    tap(game, state, "right")
    assert state["apples"] == [25]
    tap(game, state, "left")
    assert list(map(len, state["snakes"])) == [4, 4]
    a, b = state["apples"]
    assert a + b == 48
    assert not set(state["apples"]) & {pos for snake in state["snakes"] for pos in snake}


def test_snake_can_enter_vacating_tail_but_not_body():
    game = REGISTRY["snake"]
    state = {**game.new(), "snakes": [[8, 15, 16, 9], [26, 27, 34]], "apples": [3, 45]}
    tap(game, state, "right")
    assert state["snakes"][0] == [9, 8, 15, 16]
    state = {**game.new(), "snakes": [[8, 15, 16, 9, 10], [26, 27, 34]], "apples": [3, 45]}
    reject(game, state, "right")


def test_snake_corner_trap():
    game = REGISTRY["snake"]
    state = {**game.new(), "snakes": [[8, 15, 16], [0, 1, 2]], "apples": [3, 45]}
    tap(game, state, "left")
    assert state["result"] == 0
    assert not actions(game, state)


def test_snake_fourth_apple_and_move_limit():
    game = REGISTRY["snake"]
    state = {**game.new(), "snakes": [[22, 21, 14, 7, 0, 1], [26, 27, 34]], "apples": [23, 25]}
    tap(game, state, "right")
    assert state["result"] == 0
    state = {**game.new(), "turn": 1, "remaining": 1, "apples": [3, 45]}
    tap(game, state, "left")
    assert state["result"] == 2


def route_solution(state):
    """Find a route from the visible ports, without using the game's path generator."""
    board = state["board"]
    source, sink = state["source"], state["sink"]
    steps = {1: -4, 2: 1, 4: 4, 8: -1}
    opposite = {1: 4, 2: 8, 4: 1, 8: 2}

    def walk(i, entry, seen, budget):
        if i in seen or i not in range(16):
            return None
        if i == sink:
            return [] if len(seen) == 15 and entry == board[i] else None
        mask = board[i]
        for clicks in range(min(budget + 1, 4)):
            if mask & entry:
                direction = mask ^ entry
                dest = i + steps[direction]
                if abs(dest // 4 - i // 4) + abs(dest % 4 - i % 4) == 1:
                    tail = walk(dest, opposite[direction], seen | {i}, budget - clicks)
                    if tail is not None:
                        return [f"r{i}"] * clicks + tail
            mask = ((mask << 1) % 16) + (mask >> 3)
        return None

    opening = board[source]
    return walk(source + steps[opening], opposite[opening], {source}, state["remaining"])


def test_pipes_generated_routes_have_enough_turns():
    game = REGISTRY["pipes"]
    for _ in range(12):
        state = game.new()
        solution = route_solution(state)
        assert solution and len(solution) <= state["remaining"]
        for action in solution:
            tap(game, state, action)
        assert state["result"] == 3
        assert not actions(game, state)


def test_all_sudoku_templates_have_unique_completions():
    from app.games.arcade.sudoku import BASE, CLUES

    for clues in CLUES:
        puzzle = [v if i in clues else 0 for i, v in enumerate(BASE)]
        assert list(sudoku_solutions(puzzle)) == [list(BASE)]
