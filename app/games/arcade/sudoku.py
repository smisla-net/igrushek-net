"""Competitive mini-sudoku with six clues and bonuses for completing units."""

import random

from app.games.boards.common import SIDES, by_score, check_turn, rows_of
from app.locales.resources import compose, source
from app.model import Game, Invalid, State, View

from .common import screen

BASE = (1, 2, 3, 4, 3, 4, 1, 2, 2, 3, 4, 1, 4, 1, 2, 3)
# Each clue set determines BASE uniquely. All transformations below are bijections
# preserving the rows, columns and two-by-two blocks of a valid puzzle.
CLUES = (
    (0, 1, 6, 7, 8, 15),
    (0, 3, 4, 10, 13, 14),
    (0, 6, 7, 8, 10, 13),
    (1, 3, 4, 9, 10, 12),
    (1, 6, 7, 11, 12, 13),
    (2, 5, 7, 8, 11, 12),
    (3, 5, 6, 10, 12, 15),
)


def _permutation() -> list[int]:
    return [i for pair in random.sample(((0, 1), (2, 3)), 2) for i in random.sample(pair, 2)]


def _new() -> State:
    clues = random.choice(CLUES)
    digits = random.sample(range(1, 5), 4)
    rows, cols = _permutation(), _permutation()
    sources = [4 * r + c for r in rows for c in cols]
    solution = [digits[BASE[i] - 1] for i in sources]
    board = [value if i in clues else 0 for i, value in zip(sources, solution)]
    return {"turn": 0, "board": board, "solution": solution, "selected": -1, "scores": [0, 0], "last": ""}


def _view(state: State) -> View:
    selected = state["selected"] if "result" not in state else -1
    # Previous matches don't have feedback. Never infer it from the answer key.
    feedback = state.get("feedback")
    cells = []
    buttons = []
    for i, digit in enumerate(state["board"]):
        row, col = divmod(i, 4)
        shade = "⬛" if (row // 2 + col // 2) % 2 else "⬜"
        if i == selected:
            shade = "🟦"
        elif feedback and i == feedback["cell"]:
            shade = "🟩" if feedback["correct"] else "🟧"
        cells.append(shade + (str(digit) if digit else ""))
        if selected >= 0 or digit:
            buttons.append(("🔵" if i == selected else str(digit or "·"), "-"))
        else:
            buttons.append(("+", f"s{i}"))
    rows = rows_of(buttons, 4)
    if selected >= 0:
        rows.extend(
            [
                [(str(value), f"d{selected}x{value}") for value in range(1, 5)],
                [(source("boards.sudoku.change_square"), "cancel")],
            ]
        )
        prompt = source("boards.sudoku.choose_a_digit_for_below")
    else:
        prompt = source("boards.sudoku.tap_then_choose_a_digit")
        if not state["last"]:
            prompt += compose("arcade_sudoku.view")
    a, b = state["scores"]
    lines = [compose("arcade_sudoku.view_line").format(a=a, b=b, value3=state["board"].count(0))]
    if state["last"]:
        lines.append(state["last"])
    return screen(state, 4, cells, rows, prompt, lines)


def _play(state: State, player: int, action: str) -> None:
    check_turn(state, player, action)
    board, pos = state["board"], state["selected"]
    if pos < 0:
        choices = {f"s{i}": i for i, n in enumerate(board) if not n}
        if action not in choices:
            raise Invalid(source("boards.sudoku.choose_a_square_marked"))
        state["selected"] = choices[action]
        return
    if action == "cancel":
        state["selected"] = -1
        return
    guesses = {f"d{pos}x{digit}": digit for digit in range(1, 5)}
    if action not in guesses:
        raise Invalid(source("boards.sudoku.choose_a_digit_from_1"))

    board[pos] = state["solution"][pos]
    correct = guesses[action] == board[pos]
    state["feedback"] = {"cell": pos, "correct": correct}
    if correct:
        row, col = divmod(pos, 4)
        corner = (row // 2) * 8 + (col // 2) * 2
        groups = (board[4 * row : 4 * row + 4], board[col::4], [board[corner + j] for j in (0, 1, 4, 5)])
        points = 1 + sum(all(group) for group in groups)
        state["last"] = compose("arcade_sudoku.play_line").format(value1=SIDES[player], points=points)
    else:
        points = -1
        state["last"] = compose("arcade_sudoku.play_line_2").format(
            value1=SIDES[player], value2=board[pos]
        )
    state["scores"][player] += points
    state.update(turn=1 - player, selected=-1)
    if 0 not in board:
        state.update(result=by_score(*state["scores"]), reason=source("boards.common.board_full"))


SUDOKU = Game(
    "sudoku",
    source("games.boards.sudoku.title"),
    "🧩",
    "board",
    source("games.boards.sudoku.summary"),
    source("games.boards.sudoku.rules"),
    _new,
    _view,
    _play,
)
