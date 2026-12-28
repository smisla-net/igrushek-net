"""Personal progress and button guidance, with no access to puzzle answers."""

from app.locales.resources import compose, source
from app.model import Game, State

from . import pipes, snake

KEYS: frozenset[str] = frozenset({"slide", "pipes", "snake", "sudoku", "merge"})


def _location(i: int, size: int) -> str:
    row, col = divmod(i, size)
    return compose("arcade_personal.location_line").format(value1=row + 1, value2=col + 1)


def hint(game: Game, state: State, seat: int) -> str:
    """Rows are counted from the top, columns from the left, for both players."""
    active = state["turn"] == seat
    press = compose("arcade_personal.hint") if active else compose("arcade_personal.hint_2")
    match game.key:
        case "slide":
            placed = sum(tile == i + 1 for i, tile in enumerate(state["board"]))
            progress = compose("arcade_personal.hint_line").format(
                placed=placed, value2=state["remaining"]
            )
            if not active and state["remaining"] == 1:
                return compose("arcade_personal.hint_line_2").format(progress=progress)
            return compose("arcade_personal.hint_line_3").format(progress=progress, press=press)
        case "pipes":
            wet = pipes._flow(state)
            progress = compose("arcade_personal.hint_line_4").format(
                value1=len(wet), value2=state["remaining"]
            )
            if not active and state["remaining"] == 1:
                return compose("arcade_personal.hint_line_5").format(progress=progress)
            if state["sink"] in wet:
                return compose("arcade_personal.hint_line_6").format(progress=progress, press=press)
            return compose("arcade_personal.hint_line_7").format(progress=progress, press=press)
        case "snake":
            body = state["snakes"][seat]
            if not active and state["remaining"] == 1:
                return compose("arcade_personal.hint_line_8").format(
                    value1=snake.HEAD[seat], value2=len(body) - 3
                )
            return compose("arcade_personal.hint_line_9").format(
                value1=snake.HEAD[seat], value2=_location(body[0], 7), value3=len(body) - 3, press=press
            )
        case "sudoku":
            pos = state["selected"]
            if active and pos >= 0:
                action = source("boards.sudoku.choose_a_digit_for_below")
            else:
                action = compose("arcade_personal.hint_line_10").format(press=press)
            return compose("arcade_personal.hint_line_11").format(
                value1=state["scores"][seat], action=action
            )
        case "merge":
            pos = state["selected"]
            if active and pos >= 0:
                value = state["board"][pos]
                action = compose("arcade_personal.hint_line_12").format(value=value, value2=value * 2)
            else:
                action = compose("arcade_personal.hint_line_13").format(press=press)
            return compose("arcade_personal.hint_line_14").format(
                value1=state["scores"][seat], action=action
            )
        case _:
            raise ValueError(f"Unknown arcade game {game.key!r}")
