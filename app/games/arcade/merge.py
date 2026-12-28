"""Merge one pair, choose the destination, then let both columns settle."""

import random

from app.games.boards.common import SIDES, by_score, check_turn, rows_of
from app.model import Game, Invalid, State, View

from .common import neighbors, screen


def _new() -> State:
    # Eight pairs of mixed values. Mirroring guarantees at least four opening
    # merges, while vertical pairs offer different ways to leave the next board.
    half = [2] * 4 + [4] * 3 + [8]
    random.shuffle(half)
    board = []
    for a, b in zip(half[::2], half[1::2]):
        board.extend((a, b, b, a))
    return {"turn": 0, "board": board, "selected": -1, "scores": [0, 0], "last": ""}


def _pairs(board: list[int]) -> dict[int, list[int]]:
    pairs = {}
    for i, value in enumerate(board):
        if value:
            targets = [j for j in neighbors(i, 4) if board[j] == value]
            if targets:
                pairs[i] = targets
    return pairs


def _view(state: State) -> View:
    board = state["board"]
    selected = state["selected"] if "result" not in state else -1
    pairs = _pairs(board)
    cells = []
    buttons = []
    for i, value in enumerate(board):
        label = str(value) if value else ""
        if i == selected:
            cells.append("🟦" + label)
            buttons.append(("🔵 " + label, "-"))
        elif selected >= 0 and i in pairs[selected]:
            cells.append("🟩" + label)
            buttons.append(("🟢 " + label, f"m{selected}x{i}"))
        elif selected == -1 and i in pairs:
            cells.append("🟩" + label)
            buttons.append(("🟢 " + label, f"s{i}"))
        else:
            cells.append(label)
            buttons.append((label or "·", "-"))
    rows = rows_of(buttons, 4)
    if selected >= 0:
        rows.append([("Сменить число", "cancel")])
        prompt = f"Нажми 🟢 рядом с 🔵. Здесь появится сумма. За пару +{2 * board[selected]}."
    else:
        prompt = "Нажми число с 🟢, затем такое же рядом по горизонтали или вертикали.\nСумма добавится к счёту. Набери больше соперника."
    a, b = state["scores"]
    lines = [f"Очки   ① {a}    ② {b}"]
    if selected >= 0:
        number = board[selected]
        lines.append(f"{number} + {number} = {2 * number}   ·   Вариантов {len(pairs[selected])}")
    elif "result" not in state:
        lines.append(f"Вариантов слияния · {sum(map(len, pairs.values())) // 2}")
    if state["last"]:
        lines.append(state["last"])
    return screen(state, 4, cells, rows, prompt, lines)


def _play(state: State, player: int, action: str) -> None:
    check_turn(state, player, action)
    board, selected = state["board"], state["selected"]
    pairs = _pairs(board)
    if selected < 0:
        origins = {f"s{i}": i for i in pairs}
        if action not in origins:
            raise Invalid("У этого числа нет пары. Выбери число с 🟢.")
        state["selected"] = origins[action]
        return
    if action == "cancel":
        state["selected"] = -1
        return
    targets = {f"m{selected}x{i}": i for i in pairs[selected]}
    if action not in targets:
        raise Invalid("Выбери такое же число рядом по горизонтали или вертикали.")
    target = targets[action]
    points = board[target] * 2
    board[target] = points
    # Only the source column has a gap, including when the pair was vertical.
    for i in range(selected, 3, -4):
        board[i] = board[i - 4]
    board[selected % 4] = 0
    state["scores"][player] += points
    state.update(turn=1 - player, selected=-1, last=f"{SIDES[player]} Слияние · +{points}")
    if not _pairs(board):
        state.update(result=by_score(*state["scores"]), reason="Пар больше нет")


MERGE = Game(
    "merge",
    "Слияние чисел",
    "➕",
    "board",
    "Соедини равные числа по соседству. Их сумма даёт очки.",
    "Нажми два одинаковых числа с 🟢 рядом по горизонтали или вертикали. Сумма попадает во вторую "
    "клетку и в твой счёт. Числа падают вниз. Когда пар нет, побеждает тот, у кого больше очков.",
    _new,
    _view,
    _play,
)
