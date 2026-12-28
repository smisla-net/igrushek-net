"""Claim one free tile, then win over neighboring tiles of the other color."""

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
    s["log"] = f"{TOKENS[player]} {address(pos, SIZE)} · +{len(changed) + 1} к территории."
    if _moves(board, 1 - player):
        s["turn"] = 1 - player
    elif _moves(board, player):
        s["log"] += " У соперника нет хода. Ходи ещё раз."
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
        status += (
            f"\nТвой цвет {TOKENS[turn]}. Нажми клетку с плюсом.\n"
            "Ты займёшь её и перекрасишь соседей по сторонам. Крепости 🏰 сохраняют цвет.\nПобеждает тот, у кого больше клеток."
        )
    return View(
        status.strip(),
        [] if done else keyboard(hints, SIZE, legal),
        grid(hints, SIZE),
        [
            f"① Синие    {score[0]}",
            f"② Оранжевые    {score[1]}",
            f"Свободно   {board.count(None)}",
        ],
        coords="ru",
    )


GAME = Game(
    "capture",
    "Захват территории",
    "🏰",
    "board",
    "Займи клетку и перекрась соседей в свой цвет.",
    "① играет за 🔵, ② за 🟠. Выбери клетку с плюсом рядом со своей. Она и фишки соперника "
    "сверху, снизу, слева и справа станут твоими. Крепости 🟦 и 🟧 всегда сохраняют цвет. "
    "Если плюсов нет, ход автоматически переходит к сопернику. Когда ходов не останется "
    "у обоих, победит тот, у кого больше клеток.",
    new,
    view,
    play,
)
