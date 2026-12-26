"""Two turn-based snakes. New fruit comes in centrally symmetric pairs."""

import random

from app.games.boards.common import by_score, check_turn
from app.model import Game, Invalid, State, View

from .common import neighbors, screen

HEAD = ("🔵", "🟠")
BODY = ("🟦", "🟨")
DIRECTIONS = {"left": -1, "up": -7, "down": 7, "right": 1}
ARROWS = {"left": "⬅️", "up": "⬆️", "down": "⬇️", "right": "➡️"}


def _new() -> State:
    start = random.choice((9, 11, 16, 18))
    return {
        "turn": 0,
        "snakes": [[22, 21, 14], [26, 27, 34]],
        "apples": [start, 48 - start],
        "order": random.sample(range(24), 24),
        "remaining": 40,
    }


def _options(state: State) -> dict[str, int]:
    player = state["turn"]
    own = state["snakes"][player]
    other = state["snakes"][1 - player]
    # A non-growing step vacates our own tail. Apples never overlap a body.
    blocked = set(own[:-1]) | set(other)
    free = set(neighbors(own[0], 7)) - blocked
    return {name: own[0] + delta for name, delta in DIRECTIONS.items() if own[0] + delta in free}


def _refill(state: State) -> None:
    # No more than 14 cells can be occupied before a winner is declared.
    occupied = set(state["snakes"][0]) | set(state["snakes"][1])
    order = state["order"]
    i = next(pos for pos in order if pos not in occupied and 48 - pos not in occupied)
    order.remove(i)
    order.append(i)
    state["apples"] = [i, 48 - i]


def _view(state: State) -> View:
    cells = [""] * 49
    for apple in state["apples"]:
        cells[apple] = "🍎"
    for player, snake in enumerate(state["snakes"]):
        cells[snake[0]] = HEAD[player]
        for pos in snake[1:]:
            cells[pos] = BODY[player]
    moves = {} if "result" in state else _options(state)
    for pos in moves.values():
        cells[pos] = "🟩" + cells[pos]
    buttons = [(arrow, action) if action in moves else ("·", "-") for action, arrow in ARROWS.items()]
    a, b = (len(snake) - 3 for snake in state["snakes"])
    lines = [f"① 🔵 {a} из 4    ② 🟠 {b} из 4", f"Ходов осталось · {state['remaining']}"]
    return screen(state, 7, cells, [buttons], f"{HEAD[state['turn']]} Выберите направление", lines)


def _play(state: State, player: int, action: str) -> None:
    check_turn(state, player, action)
    moves = _options(state)
    if action not in moves:
        raise Invalid("Змейка может ползти только в зелёную клетку.")
    pos = moves[action]
    snake = state["snakes"][player]
    snake.insert(0, pos)
    if pos in state["apples"]:
        state["apples"].remove(pos)
    else:
        snake.pop()
    state["turn"] = 1 - player
    state["remaining"] -= 1
    if len(snake) == 7:
        state.update(result=player, reason="Собраны четыре яблока")
    elif not _options(state):
        state.update(result=player, reason="Соперник в ловушке")
    elif not state["remaining"]:
        winner = by_score(*(len(body) for body in state["snakes"]))
        state.update(result=winner, reason="Сыграно 40 ходов")
    elif not state["apples"]:
        _refill(state)


SNAKE = Game(
    "snake",
    "Две змейки",
    "🐍",
    "duel",
    "Соберите четыре яблока или перекройте дорогу сопернику.",
    "① управляет 🔵, ② управляет 🟠. По очереди делайте шаг на соседнюю зелёную клетку. "
    "Яблоко удлиняет змейку. Без яблока хвост уходит, на его место можно шагнуть. Через края "
    "и другие занятые клетки хода нет. Новые яблоки появятся, когда съедены оба. Соберите четыре "
    "или оставьте соперника без хода. Через 40 ходов побеждает тот, кто съел больше. При равенстве ничья.",
    _new,
    _view,
    _play,
)
