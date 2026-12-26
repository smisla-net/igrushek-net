"""Check generated boards with independent move oracles, including last-move wins."""

from collections import deque
from copy import deepcopy
from itertools import pairwise
from random import Random

import pytest

from app.games.arcade import GAMES, MERGE, PIPES, SLIDE, SNAKE, pipes, slide
from app.model import Invalid


def test_every_slide_deal_at_exact_distance():
    # Independent queue from the displayed target, with a move toward the
    # target stored for each visited position. No generator helpers used.
    goal = (1, 2, 3, 4, 5, 6, 7, 8, 0)
    path = {goal: []}
    queue = deque([goal])
    while queue:
        board = queue.popleft()
        if len(path[board]) == 11:
            continue
        blank = board.index(0)
        for pos, tile in enumerate(board):
            if abs(pos // 3 - blank // 3) + abs(pos % 3 - blank % 3) != 1:
                continue
            next_board = list(board)
            next_board[blank], next_board[pos] = tile, 0
            child = tuple(next_board)
            if child not in path:
                path[child] = [f"n{tile}", *path[board]]
                queue.append(child)
    expected = {b: len(p) for b, p in path.items() if 9 <= len(p) <= 11}
    assert dict(slide._deals()) == expected
    for board, distance in expected.items():
        s = {"turn": 0, "remaining": distance, "board": list(board)}
        for action in path[board]:
            SLIDE.play(s, s["turn"], action)
        assert s["result"] == 3 and s["remaining"] == 0 and tuple(s["board"]) == goal


def test_all_pipe_routes_reflected_and_solved(monkeypatch):
    # Make scrambling reproducible. Recover each target using just the route
    # and the glyphs seen by the players, including four straight/curved types.
    rng = Random(73)
    monkeypatch.setattr(pipes, "random", rng)
    turns = {"┃": "━", "━": "┃", "┗": "┏", "┏": "┓", "┓": "┛", "┛": "┗"}
    target = {(-4, 4): "┃", (-1, 1): "━", (-4, 1): "┗", (1, 4): "┏", (-1, 4): "┓", (-4, -1): "┛"}
    for route in pipes._routes():
        for flip in (0, 3, 12, 15):
            items = iter((route, flip))
            monkeypatch.setattr(rng, "choice", lambda _, choices=items: next(choices))
            s = PIPES.new()
            assert len(pipes._flow(s)) == 1
            path = [i ^ flip for i in route]
            assert path[0] == s["source"] and path[-1] == s["sink"]
            assert sorted(path) == list(range(16))
            shapes = [label for row in PIPES.view(s).rows for label, _ in row]
            solution = []
            for prev, pos, nxt in zip(path[:-2], path[1:-1], path[2:], strict=True):
                label = shapes[pos]
                expected = target[tuple(sorted((prev - pos, nxt - pos)))]
                for _ in range(4):
                    if label == expected:
                        break
                    label = turns[label]
                    solution.append(f"r{pos}")
                assert label == expected
            assert len(solution) + 4 == s["remaining"]
            s["remaining"] = len(solution)
            for action in solution:
                PIPES.play(s, s["turn"], action)
            assert s["result"] == 3 and s["remaining"] == 0


def test_merge_green_labels_and_gravity_after_each_possible_move():
    rng = Random(89)
    for _ in range(20):
        s = MERGE.new()
        while "result" not in s:
            board = s["board"]
            actions = {
                int(a[1:]) for row in MERGE.view(s).rows for label, a in row if label.startswith("🟢")
            }
            pairs = [
                (i, j)
                for i, v in enumerate(board)
                for j, w in enumerate(board)
                if v and v == w and abs(i // 4 - j // 4) + abs(i % 4 - j % 4) == 1
            ]
            assert actions == {i for i, _ in pairs}
            variations = []
            for i, j in pairs:
                copy = deepcopy(s)
                p = s["turn"]
                MERGE.play(copy, p, f"s{i}")
                MERGE.play(copy, p, f"m{i}x{j}")
                # Stable partition by column is independent of move direction.
                expected = board.copy()
                expected[i] = 0
                expected[j] *= 2
                for col in range(4):
                    expected[col::4] = sorted(expected[col::4], key=bool)
                assert copy["board"] == expected
                assert copy["scores"][p] - s["scores"][p] == board[j] * 2
                assert copy["scores"][1 - p] == s["scores"][1 - p]
                variations.append(copy)
            s = rng.choice(variations)


def test_snake_every_legal_turn_respects_collisions_and_growth():
    rng = Random(42)
    for _ in range(30):
        s = SNAKE.new()
        while "result" not in s:
            p = s["turn"]
            own, other = s["snakes"][p], s["snakes"][1 - p]
            moves = [a for row in SNAKE.view(s).rows for _, a in row if a != "-"]
            legal = {
                i
                for i in range(49)
                if abs(i // 7 - own[0] // 7) + abs(i % 7 - own[0] % 7) == 1
                and i not in other
                and i not in own[:-1]
            }
            positions = set()
            for action in moves:
                copy = deepcopy(s)
                SNAKE.play(copy, p, action)
                snake = copy["snakes"][p]
                head = snake[0]
                positions.add(head)
                assert snake[1:] == (own if head in s["apples"] else own[:-1])
                assert len(set(snake)) == len(snake)
                assert all(abs(a // 7 - b // 7) + abs(a % 7 - b % 7) == 1 for a, b in pairwise(snake))
                assert not set(snake + other).intersection(copy["apples"])
                assert not set(snake).intersection(other)
            assert positions == legal
            SNAKE.play(s, p, rng.choice(moves))


@pytest.mark.parametrize("game", GAMES, ids=lambda g: g.key)
def test_incomplete_moves_and_malformed_callbacks_are_atomic(game):
    s = game.new()
    for _ in range(5):
        before = deepcopy(s)
        action = next(a for row in game.view(s).rows for _, a in row if a not in ("-", "cancel"))
        for seat, invalid in (
            (None, action),
            (True, action),
            (2, action),
            (1 - s["turn"], action),
            (s["turn"], "n١"),
            (s["turn"], "r" + "3" * 5000),
            (s["turn"], action + "\n"),
        ):
            with pytest.raises(Invalid):
                game.play(s, seat, invalid)
            assert s == before
        game.play(s, s["turn"], action)
        if "result" in s:
            break
