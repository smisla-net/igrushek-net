"""Shared keyboard and result presentation for short two-player puzzles."""

from app.games.boards.common import end_note, rows_of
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
        note = end_note(state)
        return View(note, grid=rows_of(cells, size), lines=[*lines, note])
    return View(prompt, rows, rows_of(cells, size), lines)
