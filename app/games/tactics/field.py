"""Shared geometry. A cell is a zero-based row-major index throughout."""

from collections.abc import Iterable
from random import SystemRandom

from app.locales.coordinates import alphabet
from app.locales.resources import source
from app.model import Invalid, Rows, State

RNG = SystemRandom()
SEAT = ("①", "②")
DIRECTIONS = {"n": "↑", "e": "→", "s": "↓", "w": "←"}


def require_seat(player: int) -> None:
    if type(player) is not int or player not in (0, 1):
        raise Invalid(source("tactics.common.only_the_two_players_can"))


def active(state: State, player: int) -> None:
    require_seat(player)
    if "result" in state:
        raise Invalid(source("tactics.common.the_game_has_ended"))
    if state.get("turn", player) != player:
        raise Invalid(source("tactics.common.its_the_other_players_turn"))


def private(player: int, action: str, expected: str) -> None:
    if type(player) is not int or player not in (0, 1) or action != expected:
        raise Invalid(source("tactics.common.this_hint_is_unavailable"))


def address(pos: int, size: int, *, axis: str | None = None) -> str:
    row, col = divmod(pos, size)
    return alphabet(axis)[col] + str(row + 1)


def steps(pos: int, size: int) -> dict[str, int]:
    row, col = divmod(pos, size)
    moves = {}
    if row:
        moves["n"] = pos - size
    if col + 1 < size:
        moves["e"] = pos + 1
    if row + 1 < size:
        moves["s"] = pos + size
    if col:
        moves["w"] = pos - 1
    return moves


def nearby(pos: int, size: int) -> set[int]:
    """Up to eight neighbors, including diagonals."""
    r, c = divmod(pos, size)
    return {
        y * size + x
        for y in range(max(0, r - 1), min(size, r + 2))
        for x in range(max(0, c - 1), min(size, c + 2))
    } - {pos}


def grid(cells: list[str], size: int) -> list[list[str]]:
    return [cells[i : i + size] for i in range(0, len(cells), size)]


def choose(action: str, legal: Iterable[int]) -> int:
    for pos in legal:
        if action == f"c{pos}":
            return pos
    raise Invalid(source("tactics.common.choose_an_available_square"))


def keyboard(cells: list[str], size: int, legal: Iterable[int]) -> Rows:
    available = set(legal)
    return [
        [
            (cells[i] or "·", f"c{i}") if i in available else (cells[i] or "\u2800", "-")
            for i in range(start, start + size)
        ]
        for start in range(0, len(cells), size)
    ]


def winner(scores: list[int]) -> int:
    if scores[0] == scores[1]:
        return 2
    return int(scores[1] > scores[0])
