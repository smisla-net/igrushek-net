"""Mines duel. Draw the minefield only after the opening move is known."""

from app.model import Game, State, View

from .field import RNG, SEAT, active, address, choose, grid, keyboard, nearby, winner

SIZE = 6
COUNT = 6
ALL = set(range(SIZE * SIZE))
NEIGHBORS = [nearby(i, SIZE) for i in range(SIZE * SIZE)]


def new() -> State:
    return {
        "turn": 0,
        "open": [],
        "mines": [],
        "scores": [0, 0],
        "log": "Первый ход безопасен.",
    }


def _reveal(pos: int, mines: set[int], opened: set[int]) -> None:
    """Flood blank components and their numeric border, scoring only the initial pick."""
    queue = [pos]
    while queue:
        cell = queue.pop()
        if cell in opened:
            continue
        opened.add(cell)
        if cell not in mines and NEIGHBORS[cell].isdisjoint(mines):
            queue.extend(NEIGHBORS[cell] - opened)


def play(s: State, player: int, action: str) -> None:
    active(s, player)
    opened = set(s["open"])
    pos = choose(action, ALL - opened)
    if not opened:
        s["mines"] = RNG.sample(sorted(ALL - {pos}), COUNT)
    mines = set(s["mines"])
    _reveal(pos, mines, opened)
    s["open"] = sorted(opened)
    boom = pos in mines
    s["scores"][player] += -2 if boom else 1
    result = "мина, −2" if boom else "чисто, +1"
    s["log"] = f"{SEAT[player]} {address(pos, SIZE)} — {result}."
    if not (ALL - mines - opened) or not (mines - opened):
        s["result"] = winner(s["scores"])
    else:
        s["turn"] = 1 - player


def view(s: State) -> View:
    opened = set(s["open"])
    mines = set(s["mines"])
    done = "result" in s
    cells = [""] * (SIZE * SIZE)
    for pos in ALL if done else opened:
        if pos in mines:
            cells[pos] = "💥" if pos in opened else "💣"
        else:
            n = len(mines & NEIGHBORS[pos])
            cells[pos] = str(n) if n else "·"
    status = s["log"]
    if not done:
        status += f" {SEAT[s['turn']]} Выберите клетку."
    return View(
        status,
        [] if done else keyboard(cells, SIZE, ALL - opened),
        grid(cells, SIZE),
        [
            f"Очки   ① {s['scores'][0]}   ② {s['scores'][1]}",
            f"Скрыто мин   {COUNT - len(opened & mines)}",
            f"Открыто   {len(opened)}/{len(ALL)}",
        ],
        coords="ru",
    )


GAME = Game(
    "mines",
    "Сапёр на двоих",
    "💣",
    "board",
    "Открывайте поле по очереди. Чем меньше взрывов, тем лучше.",
    "На поле спрятано 6 мин. Первая клетка безопасна. Число показывает, сколько мин рядом с "
    "клеткой, включая диагонали и уже взорванные мины. Точка означает ноль. Безопасный ход даёт "
    "1 очко, даже если открылось сразу несколько клеток. Взрыв отнимает 2. Игра заканчивается, "
    "когда найдены все мины или открыты все безопасные клетки. Выигрывает тот, у кого больше "
    "очков.",
    new,
    view,
    play,
)
