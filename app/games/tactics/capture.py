"""Claim one free tile, then win over neighboring tiles of the other color."""

from app.model import Game, State, View

from .field import SEAT, active, address, choose, grid, keyboard, steps, winner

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


def play(s: State, player: int, action: str) -> None:
    active(s, player)
    board = s["board"]
    pos = choose(action, _moves(board, player))
    board[pos] = player
    changed = 0
    for other in NEIGHBORS[pos]:
        if other not in (0, SIZE * SIZE - 1) and board[other] == 1 - player:
            board[other] = player
            changed += 1
    s["log"] = f"{TOKENS[player]} {address(pos, SIZE)} · захват +{changed + 1}."
    if _moves(board, 1 - player):
        s["turn"] = 1 - player
    elif _moves(board, player):
        s["log"] += " У соперника нет хода."
    else:
        s["result"] = winner(_score(board))


def view(s: State) -> View:
    board = s["board"]
    turn = s["turn"]
    legal = _moves(board, turn)
    cells = ["" if owner is None else TOKENS[owner] for owner in board]
    cells[0], cells[-1] = "🟦", "🟧"
    hints = cells.copy()
    for pos in legal:
        hints[pos] = "+"
    done = "result" in s
    score = _score(board)
    status = s["log"]
    if not done:
        status += f" {SEAT[turn]} Ваш цвет {TOKENS[turn]}. Нажмите координату клетки с плюсом."
    return View(
        status.strip(),
        [] if done else keyboard(cells, SIZE, legal),
        grid(hints, SIZE),
        [
            f"① Синие    {score[0]}",
            f"② Рыжие    {score[1]}",
            f"Свободно   {board.count(None)}",
        ],
        coords="ru",
    )


GAME = Game(
    "capture",
    "Захват территории",
    "🏰",
    "board",
    "Расширяй владения от угла и переманивай соседние клетки.",
    "① — синие, ② — рыжие. Выбери пустую клетку рядом со своей, чтобы занять её и перекрасить "
    "соседей соперника. Соседство только по сторонам. Две квадратные крепости в углах всегда "
    "сохраняют цвет. Нет доступных клеток — пропуск хода. Когда ходы закончатся у обоих, "
    "победит самый большой отряд.",
    new,
    view,
    play,
)
