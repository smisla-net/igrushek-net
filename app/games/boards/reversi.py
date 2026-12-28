"""Reversi with forced passes handled as part of the preceding move."""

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
            color = "чёрных" if 0 not in board else "белых"
            reason = f"На поле не осталось {color} фишек"
        elif EMPTY not in board:
            reason = "Поле заполнено"
        else:
            reason = "Никто не может перевернуть фишку"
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
    status = f"Нажми 🟢, чтобы поставить {DISCS[player]} и перевернуть зажатые фишки."
    if board.count(EMPTY) == 60:
        status += "\nНапример, ⚫ ⚪ 🟢 станет ⚫ ⚫ ⚫. Побеждает тот, у кого больше фишек."
    if state["passed"]:
        status = f"{SIDES[1 - player]} пропускает ход. " + status
    return View(status, rows_of(buttons), rows_of(grid), [score, f"Доступно ходов · {count}"])


def _play(state: State, player: int, action: str) -> None:
    check_turn(state, player, action)
    board = state["board"]
    if action not in POSITIONS:
        raise Invalid("Нажми 🟢 на поле.")
    pos = POSITIONS[action]
    captures = _flips(board, player, pos)
    if not captures:
        raise Invalid("Здесь нечего перевернуть. Выбери 🟢.")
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
    "Зажми чужие фишки между своими, чтобы перевернуть их.",
    "① играет за ⚫, ② за ⚪. Нажми 🟢. Чужие фишки между твоими перевернутся по прямой и диагонали. "
    "Если ходов нет, ты пропускаешь ход. В конце побеждает тот, у кого больше фишек.",
    _new,
    _view,
    _play,
)
