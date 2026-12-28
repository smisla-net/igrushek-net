"""Rotate the missing bends to run a single water line through all sixteen cells."""

import random
from functools import cache
from itertools import pairwise

from app.games.boards.common import check_turn, rows_of
from app.model import Game, Invalid, State, View

from .common import neighbors, screen

# Bit order is north, east, south, west. Endpoints have one port, pipes two.
PORT = {-4: 1, 1: 2, 4: 4, -1: 8}
GLYPH = {1: "↑", 2: "→", 4: "↓", 8: "←", 3: "┗", 6: "┏", 12: "┓", 9: "┛", 5: "┃", 10: "━"}


def _clockwise(mask: int) -> int:
    return ((mask << 1) & 15) | (mask >> 3)


@cache
def _routes() -> tuple[tuple[int, ...], ...]:
    """Enumerate the short corner-starting Hamiltonian paths only once."""
    routes = []

    def extend(path: tuple[int, ...]) -> None:
        if len(path) == 16:
            routes.append(path)
            return
        for dest in neighbors(path[-1], 4):
            if dest not in path:
                extend((*path, dest))

    extend((0,))
    return tuple(routes)


def _new() -> State:
    path = random.choice(_routes())
    # Mirroring rows and/or columns preserves connections.
    mirror = random.choice((0, 3, 12, 15))
    route = [i ^ mirror for i in path]
    board = [0] * 16
    for a, b in pairwise(route):
        board[a] |= PORT[b - a]
        board[b] |= PORT[a - b]

    # Scramble by inverse moves. Include the first pipe so water cannot already
    # reach the garden at the start, even if the layout has several solutions.
    cost = 0
    for i in [route[1], *random.sample(route[2:-1], 6)]:
        turns = 1 if board[i] in (5, 10) or i == route[1] else random.randint(1, 3)
        if i == route[1] and board[i] not in (5, 10):
            turns = 2
        for _ in range(4 - turns):
            board[i] = _clockwise(board[i])
        cost += turns
    return {"turn": 0, "board": board, "source": route[0], "sink": route[-1], "remaining": cost + 4}


def _flow(state: State) -> set[int]:
    board = state["board"]
    wet = {state["source"]}
    frontier = [state["source"]]
    while frontier:
        i = frontier.pop()
        for j in neighbors(i, 4):
            if j not in wet and board[i] & PORT[j - i] and board[j] & PORT[i - j]:
                frontier.append(j)
                wet.add(j)
    return wet


def _view(state: State) -> View:
    wet = _flow(state)
    source, sink = state["source"], state["sink"]
    cells = []
    buttons = []
    for i, mask in enumerate(state["board"]):
        shape = GLYPH[mask]
        if i in (source, sink):
            token = ("💧" if i == source else "🌱") + shape
            buttons.append((token, "-"))
        else:
            token = shape
            buttons.append((shape, f"r{i}"))
        cells.append(("🟦" if i in wet else "") + token)
    lines = [
        f"С водой · {len(wet)}/16    Осталось ходов · {state['remaining']}",
        f"Старт 💧 {GLYPH[state['board'][source]]}     Финиш 🌱 {GLYPH[state['board'][sink]]}",
    ]
    if sink in wet and len(wet) < 16:
        prompt = (
            "Вода дошла до 🌱, но часть труб сухая. Поверни трубу, чтобы вода прошла через все 16 клеток."
        )
    else:
        prompt = "Нажми трубу, чтобы повернуть её на 90° ↻. Синим отмечен путь воды.\nПроведите воду от 💧 до 🌱 через все клетки."
    return screen(state, 4, cells, rows_of(buttons, 4), prompt, lines)


def _play(state: State, player: int, action: str) -> None:
    check_turn(state, player, action)
    turns = {f"r{i}": i for i in range(16) if i not in (state["source"], state["sink"])}
    if action not in turns:
        raise Invalid("Нажми на трубу. Капля и росток не крутятся.")
    pos = turns[action]
    state["board"][pos] = _clockwise(state["board"][pos])
    state["remaining"] -= 1
    state["turn"] = 1 - player
    if len(_flow(state)) == 16:
        state.update(result=3, reason="Сад полит")
    elif not state["remaining"]:
        state.update(result=4, reason="Ходы закончились")


PIPES = Game(
    "pipes",
    "Водопровод",
    "🚰",
    "coop",
    "Поворачивайте трубы. Доведите воду до ростка через все клетки.",
    "Соедините 💧 и 🌱 через все 16 клеток, пока есть ходы. Нажатие вращает трубу на 90° по часовой "
    "стрелке. Стрелки у 💧 и 🌱 показывают места стыков. Синим отмечен путь воды.",
    _new,
    _view,
    _play,
)
