"""An asymmetric co-op puzzle. Both roles see the route, neither sees the full hazards."""

from app.model import Game, Invalid, State, View

from .field import DIRECTIONS, RNG, active, address, grid, private, steps

SIZE = 6
START, PORT = 30, 5
FUEL, BATTERIES = 8, 3
WATER = [i for i in range(SIZE * SIZE) if i not in (START, PORT)]
NEIGHBORS = [steps(i, SIZE) for i in range(SIZE * SIZE)]


def _chart(s: State) -> str:
    return address(s["pos"], SIZE)


def _winnable(mines: list[int], drift: list[int]) -> bool:
    """A cell reached with more batteries in the same time dominates other routes."""
    reached = {START: BATTERIES}
    for _ in range(FUEL):
        following: dict[int, int] = {}
        for loc, power in reached.items():
            for dest in NEIGHBORS[loc].values():
                if dest in mines:
                    continue
                if PORT in (dest, drift[dest]):
                    return True
                if power:
                    following[dest] = max(following.get(dest, -1), power - 1)
                if drift[dest] not in mines:
                    following[drift[dest]] = max(following.get(drift[dest], -1), power)
        reached = following
    return False


def new() -> State:
    for _ in range(32):
        mines = RNG.sample(WATER, 7)
        drift = [RNG.choice(list(n.values())) for n in NEIGHBORS]
        if _winnable(mines, drift):
            break
    else:
        # Finite fallback: a safe current follows the north and then east coastline.
        mines = RNG.sample([p for p in WATER if p >= SIZE and p % SIZE], 7)
        for p in [24, 12, 6]:
            drift[p] = p - SIZE
        for p in [1, 3]:
            drift[p] = p + 1
    return {
        "turn": 0,
        "mines": mines,
        "drift": drift,
        "pos": START,
        "course": None,
        "power": BATTERIES,
        "fuel": FUEL,
        "visited": [START],
        "log": "Держите курс на порт Е1.",
    }


def _direction(first: int, second: int) -> str:
    return next(DIRECTIONS[k] for k, v in NEIGHBORS[first].items() if v == second)


def _course_text(s: State, dest: int) -> str:
    return f"{_direction(s['pos'], dest)} {address(dest, SIZE)}"


def secret(s: State, player: int, action: str) -> str:
    private(player, action, "?radar")
    if player == 0:
        cells = ["🟦"] * (SIZE * SIZE)
        for pos in s["mines"]:
            cells[pos] = "💣"
        cells[PORT] = "⚓"
        cells[s["pos"]] = "🚤"
        mines = " ".join(address(pos, SIZE) for pos in sorted(s["mines"]))
        return "\n".join(
            [
                "① Мины · А Б В Г Д Е",
                *[f"{n}  {''.join(row)}" for n, row in enumerate(grid(cells, SIZE), 1)],
                mines,
                "Сверьте течение с ②.",
            ]
        )
    # The route solver can see every current. Give the team the same information
    # without giving the second operator any mine locations. Keep the text under
    # Telegram's alert limit, including when all four directions are available.
    arrows = ["⚓" if cell == PORT else _direction(cell, dest) for cell, dest in enumerate(s["drift"])]
    report = [
        "② Течения после шага",
        "    А Б В Г Д Е",
        *[f"{n}  {' '.join(row)}" for n, row in enumerate(grid(arrows, SIZE), 1)],
    ]
    for dest in NEIGHBORS[s["pos"]].values():
        mark = "★ " if dest == s["course"] else ""
        drift_to = "порт" if dest == PORT else address(s["drift"][dest], SIZE)
        report.append(f"{mark}{_course_text(s, dest)} → {drift_to}")
    return "\n".join(report + ["Якорь отменяет снос."])


def play(s: State, player: int, action: str) -> None:
    active(s, player)
    if player == 0:
        dest = NEIGHBORS[s["pos"]].get(action)
        if dest is None:
            raise Invalid("Выберите направление из доступных.")
        s.update(turn=1, course=dest)
        return

    if action == "back":
        s.update(turn=0, course=None, log="Курс отменён. Уточните маршрут.")
        return
    if action not in ("drift", "anchor"):
        raise Invalid("Выберите режим движения.")
    if action == "anchor" and s["course"] == PORT:
        raise Invalid("В порту нет сноса. Выберите «В порт».")
    if action == "anchor" and not s["power"]:
        raise Invalid("Якорь разряжен.")
    route = [s["course"]]
    if action == "anchor":
        s["power"] -= 1
    elif route[0] != PORT:
        route.append(s["drift"][route[0]])

    s.update(turn=0, course=None, fuel=s["fuel"] - 1)
    origin = _chart(s)
    log = [origin]
    for cell in route:
        s["pos"] = cell
        s["visited"].append(cell)
        log.append(_chart(s))
        if cell in s["mines"]:
            s.update(result=4, log=f"Мина в {_chart(s)}. Лодка затонула.")
            return
        if cell == PORT:
            s.update(result=3, log=f"Лодка в порту за {FUEL - s['fuel']} ходов!")
            return
    s["log"] = " → ".join(log) + "."
    if not s["fuel"]:
        s.update(result=4, log="Топливо кончилось. Порт остался за горизонтом.")


def view(s: State) -> View:
    done = "result" in s
    cells = ["" for _ in NEIGHBORS]
    for pos in s["visited"]:
        cells[pos] = "·"
    cells[PORT] = "⚓"
    if done:
        for pos in s["mines"]:
            cells[pos] = "💣"
    cells[s["pos"]] = "💥" if s["pos"] in s["mines"] else "🚤"
    rows = []
    status = s["log"]
    if not done:
        if s["turn"] == 0:
            status += " ① Откройте радар. Сверьте мины и течения с ②, затем задайте курс."
            rows = [[(_course_text(s, cell), key) for key, cell in NEIGHBORS[s["pos"]].items()]]
        else:
            cells[s["course"]] = "🎯"
            dest = address(s["course"], SIZE)
            if s["course"] == PORT:
                status = "② Подтвердите вход в порт Е1. Течение здесь не действует."
            else:
                status = f"Курс на {dest}. ② Сверьте снос на радаре с минами у ①."
                if s["power"]:
                    status += f" Якорь оставит вас в {dest}."
            controls = [("В порт" if s["course"] == PORT else "По течению", "drift")]
            if s["power"] and s["course"] != PORT:
                controls.append(("Бросить якорь", "anchor"))
            rows = [controls, [("Сменить курс", "back")]]
        rows.append([("📡 Мой радар", "?radar")])
    return View(
        status,
        rows,
        grid(cells, SIZE),
        [
            f"Лодка {_chart(s)}  ·  Порт Е1",
            f"Ходы {s['fuel']}  ·  Якорь {s['power']}",
            "① Мины   ② Течения",
        ],
        coords="ru",
    )


GAME = Game(
    "radio",
    "Два радиста",
    "📡",
    "coop",
    "Один видит мины, другой — течение. Доведите лодку до порта.",
    "Дойдите из А6 в Е1 за 8 ходов. «Мой радар» у ① показывает мины, у ② — карту течений. "
    "Обсудите маршрут в чате. ① выбирает соседнюю клетку. Из неё лодку снесёт ещё на одну "
    "клетку по стрелке. ② разрешает снос или бросает якорь, чтобы остаться на выбранной клетке. "
    "У якоря 3 заряда. До движения ② может бесплатно вернуть ход ①. Мина на любом шаге губит "
    "лодку. В порту сноса нет.",
    new,
    view,
    play,
    secret,
)
