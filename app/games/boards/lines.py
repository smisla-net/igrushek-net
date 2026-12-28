"""Line-building games. Only lines passing through a new stone can win."""

from collections.abc import Iterator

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
        return end_note(state, "Поле заполнено")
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
        return f"Три {mark} в ряд. В этой игре такая линия проигрывает."
    return f"{mark} · {longest} в ряд"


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
            goal = "Не собирай три в ряд!" if reverse else f"Собери {target} в ряд."
            lines.append(goal)
            status = f"Нажми «·», чтобы поставить {MARKS[player]}. {goal}"
            if not state["moves"] and not echo:
                status += "\nДиагональ тоже считается."
            buttons = [(cell, "-") if cell else ("·", name) for cell, name in zip(cells, names)]
            if echo:
                lines[1] += f"   Ход {state['moves'] + 1} из 60"
                queue = state["order"][player]
                if len(queue) == 3:
                    oldest = queue[0]
                    cells[oldest] = "🟨" + MARKS[player]
                    warning = f"Исчезнет {MARKS[player]} на {names[oldest]} 🟨"
                    status += f"\n{warning}"
                    lines.append(warning)
                    buttons[oldest] = ("×" if player == 0 else "○", "-")
                else:
                    status += "\nУ каждого всего три знака. Четвёртый заменит самый старый."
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
            raise Invalid("Нажми пустую клетку «·».")
        board = state["board"]
        pos = positions[action]
        if board[pos] != EMPTY:
            raise Invalid("Клетка занята. Нажми «·».")
        if echo:
            queue = state["order"][player]
            if len(queue) == 3:
                board[queue.pop(0)] = EMPTY
            queue.append(pos)
        board[pos] = player
        state["moves"] += 1
        state["turn"] = 1 - player
        if any(_runs(board, pos, target, size)):
            reason = f"{MARKS[player]} · {target} в ряд"
            state.update(result=1 - player if reverse else player, reason=reason)
        elif echo:
            # Equal grids can still have different next marks to disappear.
            signature = (
                str(state["turn"]) + "/" + "/".join("".join(map(str, order)) for order in state["order"])
            )
            seen = state["seen"]
            seen[signature] = seen.get(signature, 0) + 1
            if seen[signature] == 3:
                state.update(result=2, reason="Третье повторение")
            elif state["moves"] == 60:
                state.update(result=2, reason="Сыграно 60 ходов")
        elif EMPTY not in board:
            state.update(result=2, reason="Поле заполнено")

    return Game(key, title, icon, "board", summary, rules, new, view, play)


TTT = _marks_game(
    "ttt",
    "Крестики-нолики",
    "❌",
    "Собери три знака в ряд. Диагональ тоже считается.",
    "① ставит ❌, ② ставит ⭕. Нажми пустую клетку «·». Собери три своих знака подряд по горизонтали, "
    "вертикали или диагонали. Поле заполнено без линии? Ничья.",
)
FOUR_SQUARE = _marks_game(
    "tttfour",
    "Крестики-нолики 4×4",
    "🔲",
    "Собери четыре знака подряд на поле 4×4.",
    "① ставит ❌, ② ставит ⭕. Нажми «·» и собери четыре своих знака в строке, столбце или по диагонали. "
    "Если поле заполнено без линии, ничья.",
    size=4,
    target=4,
)
FIVE = _marks_game(
    "tttfive",
    "Крестики-нолики 5×5",
    "🔳",
    "Поле 5×5, а для победы хватит четырёх в ряд.",
    "① ставит ❌, ② ставит ⭕. Нажми «·» и собери хотя бы четыре своих знака подряд по горизонтали, "
    "вертикали или диагонали. На полном поле без линии ничья.",
    size=5,
    target=4,
)
GOMOKU = _marks_game(
    "gomoku",
    "Пять в ряд · Гомоку",
    "🟤",
    "Поставь пять знаков подряд на поле 8×8.",
    "① ставит ❌, ② ставит ⭕. Нажми «·» и собери пять или больше своих знаков подряд по горизонтали, "
    "вертикали или диагонали. На полном поле без линии ничья.",
    size=8,
    target=5,
)
ECHO = _marks_game(
    "echo",
    "Исчезающие крестики",
    "💨",
    "Собери три в ряд, пока твой первый знак не исчез.",
    "Нажми «·» и собери три своих знака в ряд. Четвёртый уберёт самый старый. На поле он отмечен "
    "жёлтым, на кнопке × или ○. Ничья при третьем повторе позиции или после 60 ходов.",
)
MISERE = _marks_game(
    "misere",
    "Три в ряд наоборот",
    "🙃",
    "Кто первым соберёт три своих знака в ряд, проиграл.",
    "① ставит ❌, ② ставит ⭕. Нажми «·». Кто первым соберёт три своих знака в ряд, даже по диагонали, "
    "проиграет. Если места кончились без линии, ничья.",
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
    status = f"Нажми точку или номер столбца, чтобы бросить {DISCS[player]}. Собери 4 в ряд."
    if all(p == EMPTY for p in board):
        status += "\nФишка упадёт вниз. Диагональ тоже считается."
    return View(status, [buttons], rows_of(cells, 7), lines)


def _four_play(state: State, player: int, action: str) -> None:
    check_turn(state, player, action)
    if len(action) != 1 or action not in "1234567":
        raise Invalid("Выбери столбец от 1 до 7.")
    board = state["board"]
    col = int(action) - 1
    if board[col] != EMPTY:
        raise Invalid("Этот столбец заполнен.")
    pos = next(i for i in range(35 + col, -1, -7) if board[i] == EMPTY)
    board[pos] = player
    state["turn"] = 1 - player
    if any(_runs(board, pos, 4, 7)):
        state["result"] = player
    elif EMPTY not in board:
        state["result"] = 2


FOUR = Game(
    "four",
    "Четыре в ряд",
    "🔴",
    "board",
    "Бросай фишки в столбцы. Выстрой линию из четырёх.",
    "① играет за 🔴, ② за 🟡. Нажми номер столбца. Фишка упадёт на дно или на другую фишку. "
    "Собери четыре своих фишки подряд по горизонтали, вертикали или диагонали.",
    _four_new,
    _four_view,
    _four_play,
)
