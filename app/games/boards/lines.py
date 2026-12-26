"""Line-building games. Only lines passing through a new stone can win."""

from app.model import Game, Invalid, State, View

from .common import SIDES, check_turn, end_note, outcome, ray, rows_of, square

EMPTY = -1
MARKS = ("❌", "⭕")
DISCS = ("🔴", "🟡")


def _made_line(board: list[int], pos: int, target: int, width: int) -> bool:
    for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1)):
        length = 1
        for sign in (1, -1):
            for i in ray(pos, sign * dr, sign * dc, width, len(board) // width):
                if board[i] != board[pos]:
                    break
                length += 1
        if length >= target:
            return True
    return False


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
        lines = ["① ❌   ② ⭕", f"Ходов сделано · {state['moves']}"]
        if "result" in state:
            status = outcome(state) + " · " + end_note(state)
            lines[1] = end_note(state)
            rows = []
        else:
            status = f"Ход {SIDES[player]} {MARKS[player]} · "
            status += "Избегайте трёх в ряд" if reverse else f"Соберите {target} в ряд"
            buttons = [(cell, "-") if cell else ("·", name) for cell, name in zip(cells, names)]
            if echo:
                lines[1] = f"Ход {state['moves'] + 1} из 60"
                queue = state["order"][player]
                if len(queue) == 3:
                    oldest = queue[0]
                    warning = f"Исчезнет {MARKS[player]} на {names[oldest]}"
                    status += f"\n{warning}"
                    lines.append(warning)
                    buttons[oldest] = ("×" if player == 0 else "○", "-")
            rows = rows_of(buttons, size)
        return View(status, rows, rows_of(cells, size), lines, coords="chess" if echo else None)

    def play(state: State, player: int, action: str) -> None:
        check_turn(state, player, action)
        if action not in positions:
            raise Invalid("Выберите клетку на поле.")
        board = state["board"]
        pos = positions[action]
        if board[pos] != EMPTY:
            raise Invalid("Здесь уже стоит знак.")
        if echo:
            queue = state["order"][player]
            if len(queue) == 3:
                board[queue.pop(0)] = EMPTY
            queue.append(pos)
        board[pos] = player
        state["moves"] += 1
        state["turn"] = 1 - player
        if _made_line(board, pos, target, size):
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
    "Соберите три знака в ряд на поле 3×3.",
    "① ставит ❌, ② ставит ⭕. По очереди нажимайте свободные клетки. Три своих знака по "
    "горизонтали, вертикали или диагонали приносят победу. Если поле заполнено и линии нет, ничья.",
)
FOUR_SQUARE = _marks_game(
    "tttfour",
    "Крестики-нолики 4×4",
    "🔲",
    "Четыре знака в ряд на квадратном поле без гравитации.",
    "① ставит ❌, ② ставит ⭕. По очереди занимайте любую пустую клетку. Победит тот, "
    "кто заполнит своими знаками целую строку, столбец или одну из двух длинных диагоналей. "
    "На полном поле без линии ничья.",
    size=4,
    target=4,
)
FIVE = _marks_game(
    "tttfive",
    "Крестики-нолики 5×5",
    "🔳",
    "Поле больше, для победы нужны четыре знака подряд.",
    "По очереди занимайте свободные клетки. ① играет за ❌, ② за ⭕. Победит тот, кто первым "
    "поставит хотя бы четыре своих знака подряд по горизонтали, вертикали или диагонали. "
    "Если места не осталось и победителя нет, ничья.",
    size=5,
    target=4,
)
GOMOKU = _marks_game(
    "gomoku",
    "Гомоку 8×8",
    "🟤",
    "Пять в ряд на поле 8×8. Длинные линии тоже побеждают.",
    "Свободные правила. ① ставит ❌, ② ставит ⭕. Ходите по очереди в любую пустую клетку. "
    "Выигрывает тот, кто первым выстроит пять или больше своих знаков подряд по горизонтали, "
    "вертикали или диагонали. Если свободных клеток и победителя нет, ничья.",
    size=8,
    target=5,
)
ECHO = _marks_game(
    "echo",
    "Исчезающие знаки",
    "💨",
    "У каждого лишь три знака. Четвёртый вытесняет самый старый.",
    "① играет за ❌, ② за ⭕. Ставьте знаки по очереди на свободные клетки. При четвёртой и каждой "
    "следующей постановке ваш самый старый знак исчезает. Он отмечен маленьким × или ○. После "
    "снятия соберите три в ряд по прямой или диагонали. Ничья после 60 ходов или трёх одинаковых "
    "позиций с тем же порядком знаков и очередью хода.",
)
MISERE = _marks_game(
    "misere",
    "Три в ряд наоборот",
    "🙃",
    "Заставьте соперника собрать линию из трёх своих знаков.",
    "① играет за ❌, ② за ⭕. По очереди ставьте знаки в пустые клетки. Кто первым соберёт три "
    "своих знака по горизонтали, вертикали или диагонали, проиграет. Полное поле без линий даёт ничью.",
)


def _four_new() -> State:
    return {"turn": 0, "board": [EMPTY] * 42}


def _four_view(state: State) -> View:
    board, player = state["board"], state["turn"]
    grid = rows_of(["" if p == EMPTY else DISCS[p] for p in board], 7)
    lines = [(" " * 10).join("1234567"), "① 🔴   ② 🟡"]
    if "result" in state:
        reason = end_note(state, "Поле заполнено" if state["result"] == 2 else "Четыре в ряд")
        return View(outcome(state) + " · " + reason, grid=grid, lines=[lines[1], reason])
    buttons = [(str(i + 1), str(i + 1)) if board[i] == EMPTY else ("×", "-") for i in range(7)]
    status = f"Ход {SIDES[player]} {DISCS[player]} · Выберите столбец"
    return View(status, [buttons], grid, lines)


def _four_play(state: State, player: int, action: str) -> None:
    check_turn(state, player, action)
    if len(action) != 1 or action not in "1234567":
        raise Invalid("Выберите столбец от 1 до 7.")
    board = state["board"]
    col = int(action) - 1
    if board[col] != EMPTY:
        raise Invalid("Этот столбец заполнен.")
    pos = next(i for i in range(35 + col, -1, -7) if board[i] == EMPTY)
    board[pos] = player
    state["turn"] = 1 - player
    if _made_line(board, pos, 4, 7):
        state["result"] = player
    elif EMPTY not in board:
        state["result"] = 2


FOUR = Game(
    "four",
    "Четыре в ряд",
    "🔴",
    "board",
    "Бросайте фишки в столбцы и соберите четыре в ряд.",
    "① играет за 🔴, ② за 🟡. Нажмите номер столбца слева направо. Фишка падает до дна или до "
    "другой фишки. Соберите четыре своих фишки подряд по горизонтали, вертикали или диагонали. "
    "Заполненное поле без победной линии означает ничью.",
    _four_new,
    _four_view,
    _four_play,
)
