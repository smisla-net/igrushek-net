"""Reversi with forced passes handled as part of the preceding move."""

from app.model import Game, Invalid, State, View

from .common import DIRECTIONS, SIDES, by_score, check_turn, end_note, outcome, ray, rows_of, square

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
        note = end_note(state, "Ходов больше нет")
        return View(f"{outcome(state)} · {note}", grid=rows_of(grid), lines=[score, note])

    buttons = []
    count = 0
    for pos, cell in enumerate(grid):
        if _flips(board, player, pos):
            count += 1
            grid[pos] = "•"
            buttons.append(("🟢", square(pos)))
        else:
            buttons.append((cell or "·", "-"))
    status = f"Ход {SIDES[player]} {DISCS[player]} · Выберите 🟢"
    if state["passed"]:
        status = f"{SIDES[1 - player]} пропускает ход. " + status
    return View(status, rows_of(buttons), rows_of(grid), [score, f"Доступно ходов · {count}"])


def _play(state: State, player: int, action: str) -> None:
    check_turn(state, player, action)
    board = state["board"]
    if action not in POSITIONS:
        raise Invalid("Выберите клетку на поле.")
    pos = POSITIONS[action]
    captures = _flips(board, player, pos)
    if not captures:
        raise Invalid("Выберите пустую клетку, где можно перевернуть фишки.")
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
    "Реверси",
    "⚫",
    "board",
    "Зажимайте чужие фишки между своими, чтобы их перевернуть.",
    "① начинает за ⚫, ② играет за ⚪. Поставьте фишку на 🟢 так, чтобы между ней и другой вашей "
    "фишкой оказался непрерывный ряд чужих. Все такие ряды по прямой и диагонали перевернутся. "
    "Если ходов нет, очередь переходит сопернику. Когда оба без ходов, побеждает тот, у кого больше "
    "фишек. При равном счёте ничья.",
    _new,
    _view,
    _play,
)
