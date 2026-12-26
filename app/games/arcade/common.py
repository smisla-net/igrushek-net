"""Shared keyboard and result presentation for short two-player puzzles."""

from app.games.boards.common import SIDES, end_note, outcome, rows_of
from app.model import Rows, State, View


def neighbors(index: int, width: int) -> list[int]:
    row, col = divmod(index, width)
    return [
        r * width + c
        for r, c in ((row - 1, col), (row, col + 1), (row + 1, col), (row, col - 1))
        if 0 <= r < width and 0 <= c < width
    ]


def screen(state: State, size: int, cells: list[str], rows: Rows, prompt: str, lines: list[str]) -> View:
    if "result" in state:
        result = state["result"]
        if result in (3, 4):
            title = "Общая победа" if result == 3 else "Общее поражение"
        else:
            title = outcome(state)
        note = end_note(state)
        return View(f"{title} · {note}", grid=rows_of(cells, size), lines=[*lines, note])
    return View(f"Ход {SIDES[state['turn']]} · {prompt}", rows, rows_of(cells, size), lines)
