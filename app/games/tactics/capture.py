"""Claim one free tile, then win over neighboring tiles of the other color."""

from app.locales.resources import compose, source
from app.model import Game, State, View

from .field import active, address, choose, grid, keyboard, steps, winner

SIZE = 5
NEIGHBORS = [tuple(steps(i, SIZE).values()) for i in range(SIZE * SIZE)]
TOKENS = ("🔵", "🟠")


def new() -> State:
    return {"board": [0] + [None] * (SIZE * SIZE - 2) + [1], "turn": 0, "log": ""}


def _moves(board: list, player: int) -> list[int]:
    return [
        pos
        for pos, token in enumerate(board)
        if token is None and any(board[n] == player for n in NEIGHBORS[pos])
    ]


def _score(board: list) -> list[int]:
    return [board.count(player) for player in (0, 1)]


def flips(board: list, player: int, pos: int) -> list[int]:
    return [n for n in NEIGHBORS[pos] if n not in (0, SIZE * SIZE - 1) and board[n] == 1 - player]


def play(s: State, player: int, action: str) -> None:
    active(s, player)
    board = s["board"]
    pos = choose(action, _moves(board, player))
    board[pos] = player
    changed = flips(board, player, pos)
    for other in changed:
        board[other] = player
    s["log"] = compose("tactics_capture.play_line").format(
        value1=TOKENS[player], value2=address(pos, SIZE), value3=len(changed) + 1
    )
    if _moves(board, 1 - player):
        s["turn"] = 1 - player
    elif _moves(board, player):
        s["log"] += compose("tactics_capture.play")
    else:
        s["result"] = winner(_score(board))


def view(s: State) -> View:
    board = s["board"]
    turn = s["turn"]
    legal = _moves(board, turn)
    cells = ["" if owner is None else TOKENS[owner] for owner in board]
    cells[0], cells[-1] = "🟦🏰", "🟧🏰"
    hints = cells.copy()
    for pos in legal:
        hints[pos] = "+"
    done = "result" in s
    score = _score(board)
    status = s["log"]
    if not done:
        status += compose("tactics_capture.view_line").format(value1=TOKENS[turn])
    return View(
        status.strip(),
        [] if done else keyboard(hints, SIZE, legal),
        grid(hints, SIZE),
        [
            compose("tactics_capture.view_line_2").format(value1=score[0]),
            compose("tactics_capture.view_line_3").format(value1=score[1]),
            compose("tactics_capture.view_line_4").format(value1=board.count(None)),
        ],
        coords="ru",
    )


GAME = Game(
    "capture",
    source("games.tactics.capture.title"),
    "🏰",
    "board",
    source("games.tactics.capture.summary"),
    source("games.tactics.capture.rules"),
    new,
    view,
    play,
)
