"""Line-building games. Only lines passing through a new stone can win."""

from collections.abc import Iterator

from app.locales.resources import compose, source
from app.model import Game, Invalid, State, View

from .common import check_turn, end_note, ray, rows_of, square

EMPTY = -1
MARKS = ("❌", "⭕")
DISCS = ("🔴", "🟡")


def _runs(board: list[int], pos: int, target: int, width: int) -> Iterator[list[int]]:
    """Find whole lines, including overlines and wins in multiple directions."""
    for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1)):
        run = [pos]
        for sign in (1, -1):
            for i in ray(pos, sign * dr, sign * dc, width, len(board) // width):
                if board[i] != board[pos]:
                    break
                run.append(i)
        if len(run) >= target:
            yield run


def _finish(
    state: State,
    cells: list[str],
    target: int,
    width: int,
    *,
    marks: tuple[str, str] = MARKS,
    reverse: bool = False,
) -> str:
    """Use the final board itself so older games don't need a new last-move field."""
    if "_retired" in state or state["result"] == 2:
        return end_note(state, source("boards.common.board_full"))
    player = 1 - state["result"] if reverse else state["result"]
    longest = 0
    mark = marks[player]
    for pos, owner in enumerate(state["board"]):
        if owner != player:
            continue
        for run in _runs(state["board"], pos, target, width):
            longest = max(longest, len(run))
            for index in run:
                cells[index] = ("🟧" if reverse else "🟩") + mark
    if not longest:
        return end_note(state)
    if reverse:
        return compose("boards_lines.finish_line").format(mark=mark)
    return compose("boards_lines.finish_line_2").format(mark=mark, longest=longest)


def _marks_game(
    key: str, title: str, icon: str, summary: str, rules: str, *, size: int = 3, target: int = 3
) -> Game:
    names = [square(i, size) for i in range(size * size)]
    positions = {name: i for i, name in enumerate(names)}
    echo = key == "echo"
    reverse = key == "misere"

    def new() -> State:
        state = {"turn": 0, "board": [EMPTY] * len(names), "moves": 0}
        if echo:
            state.update(order=[[], []], seen={})
        return state

    def view(state: State) -> View:
        board, player = state["board"], state["turn"]
        cells = ["" if p == EMPTY else MARKS[p] for p in board]
        lines = ["① ❌   ② ⭕"]
        if "result" in state:
            status = _finish(state, cells, target, size, reverse=reverse)
            lines.append(status)
            rows = []
        else:
            goal = (
                source("boards.marks.avoid_three_in_a_row")
                if reverse
                else compose("boards_lines.view_line").format(target=target)
            )
            lines.append(goal)
            status = compose("boards_lines.view_line_2").format(value1=MARKS[player], goal=goal)
            if not state["moves"] and not echo:
                status += compose("boards_lines.view")
            buttons = [(cell, "-") if cell else ("·", name) for cell, name in zip(cells, names)]
            if echo:
                lines[1] += compose("boards_lines.view_line_3").format(value1=state["moves"] + 1)
                queue = state["order"][player]
                if len(queue) == 3:
                    oldest = queue[0]
                    cells[oldest] = "🟨" + MARKS[player]
                    warning = compose("boards_lines.view_line_4").format(
                        value1=MARKS[player], value2=names[oldest]
                    )
                    status += f"\n{warning}"
                    lines.append(warning)
                    buttons[oldest] = ("×" if player == 0 else "○", "-")
                else:
                    status += compose("boards_lines.view_2")
            rows = rows_of(buttons, size)
            cells = [cell or "·" for cell in cells]
        if echo:
            # This small board has chess axes. Light tiles keep black crosses
            # readable even on the renderer's dark chessboard background.
            cells = ["⬜" + cell if cell in MARKS else cell for cell in cells]
        return View(status, rows, rows_of(cells, size), lines, coords="chess" if echo else None)

    def play(state: State, player: int, action: str) -> None:
        check_turn(state, player, action)
        if action not in positions:
            raise Invalid(source("boards.marks.tap_an_empty_spot_marked"))
        board = state["board"]
        pos = positions[action]
        if board[pos] != EMPTY:
            raise Invalid(compose("boards_lines.play_error"))
        if echo:
            queue = state["order"][player]
            if len(queue) == 3:
                board[queue.pop(0)] = EMPTY
            queue.append(pos)
        board[pos] = player
        state["moves"] += 1
        state["turn"] = 1 - player
        if any(_runs(board, pos, target, size)):
            reason = compose("boards_lines.play_line").format(value1=MARKS[player], target=target)
            state.update(result=1 - player if reverse else player, reason=reason)
        elif echo:
            # Equal grids can still have different next marks to disappear.
            signature = (
                str(state["turn"]) + "/" + "/".join("".join(map(str, order)) for order in state["order"])
            )
            seen = state["seen"]
            seen[signature] = seen.get(signature, 0) + 1
            if seen[signature] == 3:
                state.update(result=2, reason=source("boards.marks.threefold_repetition"))
            elif state["moves"] == 60:
                state.update(result=2, reason=source("boards.marks.60_moves_played"))
        elif EMPTY not in board:
            state.update(result=2, reason=source("boards.common.board_full"))

    return Game(key, title, icon, "board", summary, rules, new, view, play)


TTT = _marks_game(
    "ttt",
    source("games.boards.ttt.title"),
    "❌",
    source("games.boards.ttt.summary"),
    source("games.boards.ttt.rules"),
)
FOUR_SQUARE = _marks_game(
    "tttfour",
    source("games.boards.tttfour.title"),
    "🔲",
    source("games.boards.tttfour.summary"),
    source("games.boards.tttfour.rules"),
    size=4,
    target=4,
)
FIVE = _marks_game(
    "tttfive",
    source("games.boards.tttfive.title"),
    "🔳",
    source("games.boards.tttfive.summary"),
    source("games.boards.tttfive.rules"),
    size=5,
    target=4,
)
GOMOKU = _marks_game(
    "gomoku",
    source("games.boards.gomoku.title"),
    "🟤",
    source("games.boards.gomoku.summary"),
    source("games.boards.gomoku.rules"),
    size=8,
    target=5,
)
ECHO = _marks_game(
    "echo",
    source("games.boards.echo.title"),
    "💨",
    source("games.boards.echo.summary"),
    source("games.boards.echo.rules"),
)
MISERE = _marks_game(
    "misere",
    source("games.boards.misere.title"),
    "🙃",
    source("games.boards.misere.summary"),
    source("games.boards.misere.rules"),
)


def _four_new() -> State:
    return {"turn": 0, "board": [EMPTY] * 42}


def _four_view(state: State) -> View:
    board, player = state["board"], state["turn"]
    cells = ["" if p == EMPTY else DISCS[p] for p in board]
    lines = [(" " * 10).join("1234567"), "① 🔴   ② 🟡"]
    if "result" in state:
        reason = _finish(state, cells, 4, 7, marks=DISCS)
        return View(reason, grid=rows_of(cells, 7), lines=[lines[1], reason])
    buttons = [(str(i + 1), str(i + 1)) if board[i] == EMPTY else ("×", "-") for i in range(7)]
    status = compose("boards_lines.four_view_line").format(value1=DISCS[player])
    if all(p == EMPTY for p in board):
        status += compose("boards_lines.four_view")
    return View(status, [buttons], rows_of(cells, 7), lines)


def _four_play(state: State, player: int, action: str) -> None:
    check_turn(state, player, action)
    if len(action) != 1 or action not in "1234567":
        raise Invalid(source("boards.four.choose_a_column_from_1"))
    board = state["board"]
    col = int(action) - 1
    if board[col] != EMPTY:
        raise Invalid(source("boards.four.that_column_is_full"))
    pos = next(i for i in range(35 + col, -1, -7) if board[i] == EMPTY)
    board[pos] = player
    state["turn"] = 1 - player
    if any(_runs(board, pos, 4, 7)):
        state["result"] = player
    elif EMPTY not in board:
        state["result"] = 2


FOUR = Game(
    "four",
    source("games.boards.four.title"),
    "🔴",
    "board",
    source("games.boards.four.summary"),
    source("games.boards.four.rules"),
    _four_new,
    _four_view,
    _four_play,
)
