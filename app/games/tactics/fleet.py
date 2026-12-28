"""A private fleet per player. Public rendering knows only revealed shots."""

from app.model import Game, State, View

from .field import RNG, SEAT, active, address, choose, grid, keyboard, nearby, private, require_seat

SIZE = 6
SQUARES = range(SIZE * SIZE)


def _layouts(length: int) -> list[list[int]]:
    return [
        [first + i * stride for i in range(length)]
        for first in SQUARES
        for stride in ([1, SIZE] if length > 1 else [1])
        if (first % SIZE if stride == 1 else first // SIZE) + length <= SIZE
    ]


PLACEMENTS = [_layouts(length) for length in (3, 2, 1)]


def _place() -> list[list[int]]:
    # On 6×6 even a central three-decker and a double leave room for the scout.
    fleet = []
    blocked = set()
    for layouts in PLACEMENTS:
        ship = RNG.choice([cells for cells in layouts if blocked.isdisjoint(cells)])
        fleet.append(ship.copy())
        for pos in ship:
            blocked.add(pos)
            blocked.update(nearby(pos, SIZE))
    return fleet


def new() -> State:
    return {
        "ships": [_place(), _place()],
        "turn": 0,
        "shots": [[], []],  # indexed by shooter
        "log": "",
    }


def _radar(state: State, shooter: int) -> list[str]:
    ships = state["ships"][1 - shooter]
    shots = set(state["shots"][shooter])
    cells = ["·"] * len(SQUARES)
    for pos in shots:
        cells[pos] = "🔹"
    for ship in ships:
        sunk = shots.issuperset(ship)
        for pos in ship:
            if pos not in shots:
                continue
            cells[pos] = "☠️" if sunk else "💥"
            # Hulls are straight and never touch, so even before a ship sinks,
            # every diagonal neighbor of an observed hit is known to be water.
            for other in nearby(pos, SIZE) - shots:
                diagonal = abs(pos - other) in (SIZE - 1, SIZE + 1)
                if sunk or diagonal:
                    cells[other] = ""
    return cells


def _targets(cells: list[str]) -> list[int]:
    return [i for i in SQUARES if cells[i] == "·"]


def _afloat(state: State, owner: int) -> int:
    hits = set(state["shots"][1 - owner])
    return sum(not hits.issuperset(ship) for ship in state["ships"][owner])


def play(state: State, player: int, action: str) -> None:
    active(state, player)
    pos = choose(action, _targets(_radar(state, player)))
    target = state["ships"][1 - player]
    shots = state["shots"][player]
    shots.append(pos)
    ship = next((ship for ship in target if pos in ship), None)
    if ship is None:
        result = "🔹 мимо."
        state["turn"] = 1 - player
    elif set(shots).issuperset(ship):
        result = "☠️ корабль потоплен!"
        if not _afloat(state, 1 - player):
            state["result"] = player
            result = "☠️ потоплен последний корабль!"
    else:
        result = "💥 попадание!"
    state["log"] = f"{SEAT[player]} {address(pos, SIZE)} · {result}"


def last_shot(state: State) -> str:
    # Older saved matches appended a field switch to the last miss.
    return state["log"].partition(" Теперь на поле выстрелы ")[0].replace(" — ", " · ")


def view(state: State) -> View:
    shooter = state["turn"]
    cells = _radar(state, shooter)
    done = "result" in state
    if done:
        cells = ["" if cell == "·" else cell for cell in cells]
    rows = [] if done else keyboard(cells, SIZE, _targets(cells))
    if not done:
        rows.append([("🗺 Моя карта", "?map"), ("⚓ Мой флот", "?fleet")])
    last = last_shot(state)
    target = f"выстрелы {SEAT[shooter]} по флоту {SEAT[1 - shooter]}"
    status = f"На поле {target}."
    if last:
        status = f"Последний выстрел · {last}\n{status}"
    if not done:
        if not any(state["shots"]):
            status += (
                "\n🎯 Потопи три корабля соперника. Нажми на точку, чтобы выстрелить."
                "\n🗺 «Моя карта» покажет твои корабли только тебе."
            )
        elif state["shots"][shooter] and cells[state["shots"][shooter][-1]] in ("💥", "☠️"):
            status += (
                "\n🎯 Стреляй ещё раз. Нажми на точку. Пустые клетки исключены, в них точно нет кораблей."
            )
        else:
            status += "\n🎯 Нажми на точку, чтобы выстрелить. 🔹 означает промах."
    return View(
        status,
        rows,
        grid(cells, SIZE),
        [
            target.capitalize(),
            *([last] if last else []),
            f"На плаву   ① {_afloat(state, 0)}   ② {_afloat(state, 1)}",
            f"Выстрелов   ① {len(state['shots'][0])}   ② {len(state['shots'][1])}",
        ],
        coords="ru",
    )


def defense(state: State, player: int) -> View:
    """Private projection for one seat. Never send through the shared media endpoint."""
    require_seat(player)
    hits = set(state["shots"][1 - player])
    cells = ["🔹" if pos in hits else "" for pos in SQUARES]
    for ship in state["ships"][player]:
        for pos in ship:
            cells[pos] = "💥" if pos in hits else "🟩⚓"
    lines = [f"Выстрелы {SEAT[1 - player]} по твоему флоту"]
    if hits:
        pos = state["shots"][1 - player][-1]
        hull = next((ship for ship in state["ships"][player] if pos in ship), None)
        result = "🔹 мимо"
        if hull:
            result = "☠️ потоплен" if hits.issuperset(hull) else "💥 попадание"
        lines.append(f"Последний по тебе · {address(pos, SIZE)} · {result}")
    lines.append("⚓ Целая палуба    💥 Попадание    🔹 Мимо")
    return View("", grid=grid(cells, SIZE), lines=lines, coords="ru")


def secret(state: State, player: int, action: str) -> str:
    private(player, action, "?map" if action == "?map" else "?fleet")
    shots = set(state["shots"][1 - player])
    own = state["ships"][player]
    cells = ["🔹" if pos in shots else "🟦" for pos in SQUARES]
    ships = []
    for ship in own:
        for pos in ship:
            cells[pos] = "💥" if pos in shots else "⬜"
        ships.append(" ".join(address(pos, SIZE) + ("×" if pos in shots else "") for pos in ship))
    return "\n".join(
        [
            f"Выстрелы {SEAT[1 - player]} по тебе · А Б В Г Д Е",
            *[f"{n}  {''.join(row)}" for n, row in enumerate(grid(cells, SIZE), 1)],
            "⬜ корабль  💥 удар  🔹 мимо",
            " / ".join(ships),
        ]
    )


GAME = Game(
    "fleet",
    "Морской бой",
    "⚓",
    "duel",
    "Потопи три корабля соперника раньше, чем он найдёт твои.",
    "Потопи все 3 корабля соперника. Бот ставит каждому по кораблю на 3, 2 и 1 клетку. "
    "Они не касаются даже углами. Для выстрела нажми на точку. После 💥 попадания или "
    "☠️ потопления стреляй ещё раз. При промахе ход переходит к сопернику, и поле покажет "
    "его выстрелы. 🔹 Промах. Пустые клетки уже исключены.\nНажми «Моя карта», чтобы увидеть "
    "свои корабли, или «Мой флот», чтобы узнать их координаты. Ответ виден только тебе.",
    new,
    view,
    play,
    secret,
)
