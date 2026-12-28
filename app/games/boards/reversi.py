"""Reversi with forced passes handled as part of the preceding move."""

from app.locales.resources import compose, source
from app.model import Game, Invalid, State, View

from .common import DIRECTIONS, SIDES, by_score, check_turn, end_note, ray, rows_of, square

EMPTY = -1
DISCS = ("⚫", "⚪")
POSITIONS = {square(i): i for i in range(64)}


def _new() -> State:
    board = [EMPTY] * 64
    board[27:29] = [0, 1]
    board[35:37] = [1, 0]
    return {"turn": 0, "board": board, "passed": False}


def _flips(board: list[int], player: int, pos: int) -> list[int]:
    if board[pos] != EMPTY:
        return []
    captures = []
    for dr, dc in DIRECTIONS:
        chain = []
        for index in ray(pos, dr, dc):
            owner = board[index]
            if owner == 1 - player:
                chain.append(index)
                continue
            if owner == player:
                captures.extend(chain)
            break
    return captures


def _can_move(board: list[int], player: int) -> bool:
    return any(_flips(board, player, pos) for pos in range(64))


def _view(state: State) -> View:
    board, player = state["board"], state["turn"]
    score = f"① ⚫ {board.count(0)}   ② ⚪ {board.count(1)}"
    grid = ["" if p == EMPTY else DISCS[p] for p in board]
    if "result" in state:
        if 0 not in board or 1 not in board:
            color = compose("boards_reversi.view") if 0 not in board else compose("boards_reversi.view_2")
            reason = compose("boards_reversi.view_line").format(color=color)
        elif EMPTY not in board:
            reason = source("boards.common.board_full")
        else:
            reason = source("boards.reversi.neither_player_can_flip_a")
        note = end_note(state, reason)
        return View(f"{note}.\n{score}", grid=rows_of(grid), lines=[score, note])

    buttons = []
    count = 0
    for pos, cell in enumerate(grid):
        if _flips(board, player, pos):
            count += 1
            grid[pos] = "🟢"
            buttons.append(("🟢", square(pos)))
        else:
            buttons.append((cell or "·", "-"))
    status = compose("boards_reversi.view_line_2").format(value1=DISCS[player])
    if board.count(EMPTY) == 60:
        status += compose("boards_reversi.view_3")
    if state["passed"]:
        status = compose("boards_reversi.view_line_3").format(value1=SIDES[1 - player]) + status
    return View(
        status,
        rows_of(buttons),
        rows_of(grid),
        [score, compose("boards_reversi.view_line_4").format(count=count)],
    )


def _play(state: State, player: int, action: str) -> None:
    check_turn(state, player, action)
    board = state["board"]
    if action not in POSITIONS:
        raise Invalid(source("boards.reversi.tap_on_the_board"))
    pos = POSITIONS[action]
    captures = _flips(board, player, pos)
    if not captures:
        raise Invalid(compose("boards_reversi.play_error"))
    board[pos] = player
    for idx in captures:
        board[idx] = player
    state["passed"] = not _can_move(board, 1 - player)
    if not state["passed"]:
        state["turn"] = 1 - player
    elif not _can_move(board, player):
        state["result"] = by_score(board.count(0), board.count(1))


REVERSI = Game(
    "reversi",
    source("games.boards.reversi.title"),
    "⚫",
    "board",
    source("games.boards.reversi.summary"),
    source("games.boards.reversi.rules"),
    _new,
    _view,
    _play,
)
