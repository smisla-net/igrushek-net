"""The eight-puzzle, dealt by exact shortest-path distance from the goal."""

import random
from collections import deque
from functools import cache

from app.games.boards.common import check_turn, rows_of
from app.locales.resources import compose, source
from app.model import Game, Invalid, State, View

from .common import neighbors, screen

GOAL = (1, 2, 3, 4, 5, 6, 7, 8, 0)
ARROW = {-3: "↑", 3: "↓", -1: "←", 1: "→"}


@cache
def _deals() -> tuple[tuple[tuple[int, ...], int], ...]:
    queue = deque([(GOAL, 0)])
    seen = {GOAL}
    deals = []
    while queue:
        board, depth = queue.popleft()
        if depth >= 9:
            deals.append((board, depth))
        if depth == 11:
            continue
        blank = board.index(0)
        for pos in neighbors(blank, 3):
            cells = list(board)
            cells[blank], cells[pos] = cells[pos], 0
            child = tuple(cells)
            if child not in seen:
                queue.append((child, depth + 1))
                seen.add(child)
    return tuple(deals)


def _new() -> State:
    board, depth = random.choice(_deals())
    return {"turn": 0, "board": list(board), "remaining": depth + 6}


def _view(state: State) -> View:
    board = state["board"]
    blank = board.index(0)
    cells = [
        ("🟩" if tile == GOAL[i] else "") + str(tile) if tile else "" for i, tile in enumerate(board)
    ]
    buttons = [
        (f"{tile} {ARROW[blank - i]}", f"n{tile}")
        if i in neighbors(blank, 3)
        else (str(tile) if tile else "·", "-")
        for i, tile in enumerate(board)
    ]
    lines = [
        compose("arcade_slide.view_line").format(value1=state["remaining"]),
        source("boards.slide.goal_1_2_3_4"),
    ]
    prompt = compose("arcade_slide.view")
    if state["remaining"] == 1:
        prompt = compose("arcade_slide.view_2")
    return screen(state, 3, cells, rows_of(buttons, 3), prompt, lines)


def _play(state: State, player: int, action: str) -> None:
    check_turn(state, player, action)
    board = state["board"]
    blank = board.index(0)
    choices = {f"n{board[i]}": i for i in neighbors(blank, 3)}
    if action not in choices:
        raise Invalid(source("boards.slide.tap_a_tile_with_an_3"))
    pos = choices[action]
    board[blank], board[pos] = board[pos], 0
    state["remaining"] -= 1
    state["turn"] = 1 - player
    if tuple(board) == GOAL:
        state.update(result=3, reason=source("boards.slide.all_tiles_in_place"))
    elif not state["remaining"]:
        state.update(result=4, reason=source("boards.common.out_of_moves"))


SLIDE = Game(
    "slide",
    source("games.boards.slide.title"),
    "🔢",
    "coop",
    source("games.boards.slide.summary"),
    source("games.boards.slide.rules"),
    _new,
    _view,
    _play,
)
