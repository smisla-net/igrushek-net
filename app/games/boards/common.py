"""Shared geometry for boards stored row by row, seen from the first player's side."""

from collections.abc import Collection, Iterator

from app.locales.resources import compose, source
from app.model import Invalid, Rows, State

SIDES = ("①", "②")
DIAGONALS = ((-1, -1), (-1, 1), (1, -1), (1, 1))
DIRECTIONS = (*DIAGONALS, (-1, 0), (1, 0), (0, -1), (0, 1))


def check_turn(state: State, player: int, action: str) -> None:
    if "result" in state:
        raise Invalid(source("boards.common.this_game_is_over"))
    if player != state["turn"] or type(player) is not int:
        raise Invalid(source("boards.common.wait_for_your_turn"))
    if not isinstance(action, str) or not 1 <= len(action) <= 20 or not action.isascii():
        raise Invalid(source("boards.common.choose_a_move_on_the"))


def square(index: int, size: int = 8) -> str:
    row, col = divmod(index, size)
    return "abcdefgh"[col] + str(size - row)


def ray(index: int, dr: int, dc: int, width: int = 8, height: int = 8) -> Iterator[int]:
    row, col = divmod(index, width)
    row, col = row + dr, col + dc
    while 0 <= row < height and 0 <= col < width:
        yield row * width + col
        row, col = row + dr, col + dc


def rows_of[T](cells: list[T], width: int = 8) -> list[list[T]]:
    return [cells[i : i + width] for i in range(0, len(cells), width)]


def by_score(first: int, second: int) -> int:
    if first == second:
        return 2
    return 0 if first > second else 1


def piece_keyboard(
    cells: list[str],
    selected: str,
    choices: Collection[str],
    *,
    captures: Collection[str] = (),
    can_cancel: bool = True,
) -> Rows:
    """Bind each destination to its origin, including in repeated jumps."""
    buttons = []
    for index, cell in enumerate(cells):
        name = square(index)
        if name == selected:
            buttons.append(("🔵", "-"))
        elif name not in choices:
            buttons.append((cell or "·", "-"))
        elif selected:
            buttons.append(("🎯" if name in captures else "🟢", "m" + selected + name))
        else:
            buttons.append((cell, "s" + name))
    rows = rows_of(buttons)
    if selected and can_cancel:
        rows.append([(source("boards.common.cancel"), "cancel")])
    return rows


def end_note(state: State, default: str = source("boards.common.game_over")) -> str:
    if "_retired" in state:
        return compose("boards_common.end_note_line").format(value1=SIDES[state["_retired"]])
    return state.get("reason", default)


def highlight(cells: list[str], selected: str, choices: Collection[str]) -> list[list[str]]:
    """Keep the piece visible under the banner's selected and legal-square colours."""
    if not selected:
        return rows_of(cells)
    return rows_of(
        [
            ("🟦" if square(i) == selected else "🟩" if square(i) in choices else "") + cell
            for i, cell in enumerate(cells)
        ]
    )
