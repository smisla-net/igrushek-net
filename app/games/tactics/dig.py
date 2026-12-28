"""Coordinate a dig. Clues count every tomb, including those already excavated."""

from app.games.duels.common import available, simultaneous, submit
from app.model import Game, State, View

from .field import RNG, address, choose, grid, keyboard, nearby, private

SIZE = 4
DAYS = 6
CELLS = range(SIZE * SIZE)


def new() -> State:
    return {**simultaneous(), "tombs": RNG.sample(CELLS, 3), "survey": [], "opened": []}


def _legal(s: State) -> list[int]:
    return [i for i in CELLS if i not in s["survey"] or (i in s["tombs"] and i not in s["opened"])]


def play(s: State, player: int, action: str) -> None:
    available(s, player)
    cell = choose(action, _legal(s))
    pair = submit(s, player, cell)
    if pair is None:
        return
    first, second = pair
    marked = []
    visited = sorted(set(pair))
    for pos in visited:
        if pos not in s["survey"]:
            s["survey"].append(pos)
        if pos in s["tombs"]:
            marked.append(address(pos, SIZE))
    if marked and first == second:
        s["opened"].append(first)
        s["last"] = f"Вместе открыли гробницу в {marked[0]}!"
    elif marked:
        noun = "Вход" if len(marked) == 1 else "Входы"
        s["last"] = f"🏺 {noun} в {' и '.join(marked)}."
    else:
        spots = " и ".join(address(i, SIZE) for i in visited)
        s["last"] = f"В {spots} только песок."
    if len(s["opened"]) >= 2:
        s["result"] = 3
    elif len(s["opened"]) + DAYS - s["rounds"] < 2:
        s["result"] = 4
        s["last"] += (
            " Время истекло."
            if s["rounds"] == DAYS
            else " За последний день уже не открыть две гробницы."
        )


def task(s: State) -> str:
    """Use surveyed locations only. A joint blind pick can win even on the last day."""
    visible = sorted(set(s["survey"]).intersection(s["tombs"]).difference(s["opened"]))
    if visible:
        spots = ", ".join(address(i, SIZE) for i in visible)
        return f"🏺 Видимые входы · {spots}\nДоговоритесь об одном входе и оба нажмите его."
    if DAYS - s["rounds"] <= 2 - len(s["opened"]):
        return (
            "⏳ Времени на разведку нет. Выберите одну точку и оба нажмите её. "
            "Если там гробница, вы сразу её откроете."
        )
    return (
        "⛏ Разведайте две разные точки. Числа покажут, сколько гробниц вокруг.\n"
        "Если оба попадёте на одну гробницу, сразу её откроете."
    )


def secret(s: State, player: int, action: str) -> str:
    private(player, action, "?pick")
    spot = s["pending"][player]
    if spot is None:
        return "Клетка пока не выбрана.\n" + task(s)
    return f"Твой выбор · {address(spot, SIZE)}. Осталось дождаться второго археолога."


def view(s: State) -> View:
    done = "result" in s
    cells = ["·"] * len(CELLS)
    for i in CELLS:
        if done or i in s["survey"]:
            if i in s["tombs"]:
                cells[i] = "🏆" if i in s["opened"] else "🏺"
            else:
                cells[i] = str(len(nearby(i, SIZE).intersection(s["tombs"])))
    rows = []
    if not done:
        rows = keyboard(cells, SIZE, _legal(s))
        rows.append([("⛏ Мой выбор", "?pick")])
    intro = s["last"] or "Откройте любые 2 из 3 гробниц за 6 дней."
    status = intro if done else f"{intro}\n{task(s)}"
    return View(
        status,
        rows,
        grid(cells, SIZE),
        [
            f"День {s['rounds'] + (not done)}/{DAYS}",
            f"Открыто {len(s['opened'])} из {len(s['tombs'])}   ·   Цель 2",
            "🏺 Закрыто   🏆 Открыто" if done else "🏺 Сюда вдвоём",
        ],
        coords="ru",
    )


GAME = Game(
    "dig",
    "Археологи",
    "🏺",
    "coop",
    "Найдите две гробницы. Чтобы открыть их, копайте вместе.",
    "На карте 3 гробницы. Откройте любые 2 за 6 дней. Каждый день оба тайно выбирают клетку. "
    "На разных клетках вы быстрее разведаете поле. Цифры показывают число гробниц вокруг, "
    "включая диагонали и уже открытые гробницы. Один археолог находит вход 🏺. "
    "Чтобы открыть гробницу 🏆, оба нажмите её в один день. Так можно открыть даже скрытую "
    "гробницу с первой попытки. Игра заканчивается, когда на победу уже не хватает дней.",
    new,
    view,
    play,
    secret,
)
