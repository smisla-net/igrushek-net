"""Coordinate a dig. Clues count every tomb, including those already excavated."""

from app.games.duels.common import available, prompt, simultaneous, submit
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
    for pos in set(pair):
        if pos not in s["survey"]:
            s["survey"].append(pos)
        if pos in s["tombs"]:
            marked.append(address(pos, SIZE))
    if marked and first == second:
        s["opened"].append(first)
        s["last"] = f"Вместе открыли гробницу в {marked[0]}!"
    elif marked:
        s["last"] = "Найдена гробница! " + ", ".join(marked) + ". Нужны двое."
    else:
        s["last"] = "Только песок. Сверьте цифры на карте."
    if len(s["opened"]) >= 2:
        s["result"] = 3
    elif s["rounds"] == DAYS:
        s.update(result=4, last="Время истекло. Все тайники отмечены на карте.")


def secret(s: State, player: int, action: str) -> str:
    private(player, action, "?pick")
    spot = s["pending"][player]
    if spot is None:
        return "Вы ещё не выбрали клетку. Для вскрытия гробницы договоритесь о месте встречи."
    return f"Вы выбрали {address(spot, SIZE)}. Осталось дождаться второго археолога."


def view(s: State) -> View:
    done = "result" in s
    cells = [""] * len(CELLS)
    for i in CELLS:
        if done or i in s["survey"]:
            if i in s["tombs"]:
                cells[i] = "🏆" if i in s["opened"] else "🏺"
            else:
                cells[i] = str(len(nearby(i, SIZE).intersection(s["tombs"])))
    rows = []
    if not done:
        rows = keyboard(cells, SIZE, _legal(s))
        for i in s["survey"]:
            if cells[i] == "🏺":
                rows[i // SIZE][i % SIZE] = (f"🏺{address(i, SIZE)}", f"c{i}")
        rows.append([("⛏ Мой выбор", "?pick")])
    status = " ".join(filter(None, (s["last"], prompt(s, "Оба выберите место раскопок."))))
    return View(
        status,
        rows,
        grid(cells, SIZE),
        [
            f"День {s['rounds'] + (not done)}/{DAYS}",
            f"Открыто {len(s['opened'])} из 2",
            "🏺 Сюда вдвоём",
        ],
        coords="ru",
    )


GAME = Game(
    "dig",
    "Археологи",
    "🏺",
    "coop",
    "Обследуйте пустыню и откройте две гробницы за шесть дней.",
    "На карте 3 гробницы. Откройте любые 2 за 6 дней. Каждый день оба тайно выбирают клетку. На "
    "песке появится число соседних гробниц, включая диагонали и уже открытые. Один "
    "исследователь находит вход 🏺. Чтобы открыть гробницу 🏆, нажмите на одно и то же место в "
    "один день. Разделяйтесь для разведки и встречайтесь для раскопок.",
    new,
    view,
    play,
    secret,
)
