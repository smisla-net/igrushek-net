"""An asymmetric co-op puzzle. Both roles see the route, neither sees the full hazards."""

from app.model import Game, Invalid, State, View

from .field import DIRECTIONS, RNG, active, address, grid, private, require_seat, steps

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
        "log": "Доведите лодку из А6 в порт Е1 за 8 ходов.",
    }


def direction(first: int, second: int) -> str:
    return next(DIRECTIONS[k] for k, v in NEIGHBORS[first].items() if v == second)


def _course_text(s: State, dest: int) -> str:
    return f"{direction(s['pos'], dest)} {address(dest, SIZE)}"


def course_report(s: State, player: int) -> str:
    """Lead with the selected cell. Each operator may consult just one hazard layer."""
    require_seat(player)
    dest = s["course"]
    if dest is None:
        return ""
    cell = address(dest, SIZE)
    if dest == PORT:
        return f"★ {cell} · порт без сноса"
    if player == 0:
        return f"★ {cell} · " + (
            "мина! Попроси ② сменить курс." if dest in s["mines"] else "без мины. Сверь снос с ②."
        )
    anchor = f"Якорь · {cell}" if s["power"] else "Якорей нет"
    return f"★ Снос {cell} → {address(s['drift'][dest], SIZE)}   {anchor}"


def secret(s: State, player: int, action: str) -> str:
    private(player, action, "?radar")
    course = course_report(s, player)
    if player == 0:
        cells = ["🟦"] * (SIZE * SIZE)
        for pos in s["mines"]:
            cells[pos] = "💣"
        cells[PORT] = "⚓"
        cells[s["pos"]] = "🚤"
        mines = " ".join(address(pos, SIZE) for pos in sorted(s["mines"]))
        return "\n".join(
            [
                course or "① Мины · Сверь снос с ②",
                "    А Б В Г Д Е",
                *[f"{n}  {''.join(row)}" for n, row in enumerate(grid(cells, SIZE), 1)],
                mines,
            ]
        )
    # The route solver can see every current. Give the team the same information
    # without giving the second operator any mine locations. Keep the text under
    # Telegram's alert limit, including when all four directions are available.
    arrows = ["⚓" if cell == PORT else direction(cell, dest) for cell, dest in enumerate(s["drift"])]
    report = [
        course or "② Течения после шага",
        "    А Б В Г Д Е",
        *[f"{n}  {' '.join(row)}" for n, row in enumerate(grid(arrows, SIZE), 1)],
    ]
    if course:
        advice = "Нажми «В порт»." if s["course"] == PORT else "Сверь обе клетки с ①. Курс можно сменить."
        return "\n".join([*report, advice])
    anchor = "Якорь отменяет снос." if s["power"] else "Якорей нет."
    return "\n".join(report + landings(s) + [anchor])


def landings(s: State) -> list[str]:
    """Public to the current operator only, independent of all mine positions."""
    report = []
    for dest in NEIGHBORS[s["pos"]].values():
        mark = "★ " if dest == s["course"] else ""
        drift_to = "порт" if dest == PORT else address(s["drift"][dest], SIZE)
        report.append(f"{mark}{_course_text(s, dest)} → {drift_to}")
    return report


def play(s: State, player: int, action: str) -> None:
    active(s, player)
    if player == 0:
        dest = NEIGHBORS[s["pos"]].get(action)
        if dest is None:
            raise Invalid("Выберите направление из доступных.")
        s.update(turn=1, course=dest)
        return

    if action == "back":
        s.update(turn=0, course=None, log="Курс отменён. Ход и заряды не потрачены.")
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
    log = [_chart(s)]
    for cell in route:
        s["pos"] = cell
        s["visited"].append(cell)
        log.append(_chart(s))
        if cell in s["mines"]:
            s.update(result=4, log=" → ".join(log) + f". Мина в {_chart(s)}. Лодка затонула.")
            return
        if cell == PORT:
            s.update(
                result=3,
                log=" → ".join(log) + f". Лодка в порту! Сделано ходов · {FUEL - s['fuel']} из {FUEL}.",
            )
            return
    s["log"] = " → ".join(log) + (" · бросили якорь." if action == "anchor" else ".")
    if not s["fuel"]:
        s["result"] = 4
        s["log"] += " Топливо кончилось. До порта не добрались."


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
            if s["fuel"] == FUEL:
                status += "\nОба нажмите «Мой радар». У ① карта мин, у ② карта течений."
            status += "\nСверьте путь в чате. Затем ① выбирает стрелкой безопасную клетку."
            rows = [[(_course_text(s, cell), key) for key, cell in NEIGHBORS[s["pos"]].items()]]
        else:
            cells[s["course"]] = "🎯"
            dest = address(s["course"], SIZE)
            if s["course"] == PORT:
                status = "⚓ Курс на Е1. Здесь нет течения.\nНажми «В порт», чтобы завершить путь."
            else:
                status = (
                    f"🎯 Курс на {dest}. Нажми «Мой радар». Снос указан в первой строке для ②.\n"
                    "Сверь обе клетки с картой мин у ①. Обе безопасны? Жми «По течению»."
                )
                if s["power"]:
                    status += f"\n⚓ «Бросить якорь» остановит лодку в {dest}. От мины там он не спасёт."
                else:
                    status += "\n⚓ Якорей нет."
                status += "\n↩ Сменить курс можно бесплатно."
            controls = [("В порт" if s["course"] == PORT else "По течению", "drift")]
            if s["power"] and s["course"] != PORT:
                controls.append(("Бросить якорь", "anchor"))
            rows = [controls, [("Сменить курс", "back")]]
        rows.append([("📡 Мой радар", "?radar")])
    progress = (
        f"Сделано ходов · {FUEL - s['fuel']} из {FUEL}" if done else f"Осталось ходов · {s['fuel']}"
    )
    return View(
        status,
        rows,
        grid(cells, SIZE),
        [
            f"Лодка {_chart(s)}  ·  Порт Е1",
            f"{progress}  ·  Якорей {s['power']}",
            "① Мины   ② Течения",
        ],
        coords="ru",
    )


GAME = Game(
    "radio",
    "Два радиста",
    "📡",
    "coop",
    "Сравните карты мин и течений. Доведите лодку до порта.",
    "Доберитесь из А6 в Е1 за 8 ходов. Нажмите «Мой радар» и обсудите путь в чате. "
    "① видит мины и выбирает соседнюю клетку. ② видит течения и решает, плыть ли из неё "
    "ещё на одну клетку по стрелке. Якорь отменяет второй шаг. У него 3 заряда. "
    "Пока лодка не двинулась, ② может бесплатно вернуть выбор курса ①. "
    "Мина на любом шаге губит лодку. В порту сноса нет.",
    new,
    view,
    play,
    secret,
)
