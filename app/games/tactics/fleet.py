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
        "log": "Выберите цель для первого выстрела.",
    }


def _radar(state: State, shooter: int) -> list[str]:
    ships = state["ships"][1 - shooter]
    shots = set(state["shots"][shooter])
    cells = ["" for _ in SQUARES]
    for pos in shots:
        cells[pos] = "•"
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
                    cells[other] = "·"
    return cells


def _targets(cells: list[str]) -> list[int]:
    return [i for i in SQUARES if not cells[i]]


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
        result = "мимо. Поле сменилось."
        state["turn"] = 1 - player
    elif set(shots).issuperset(ship):
        result = "потоплен!"
        if not _afloat(state, 1 - player):
            state["result"] = player
            result = "потоплен последний корабль!"
    else:
        result = "попадание!"
    state["log"] = f"{SEAT[player]} {address(pos, SIZE)} — {result}"


def view(state: State) -> View:
    shooter = state["turn"]
    cells = _radar(state, shooter)
    done = "result" in state
    rows = [] if done else keyboard(cells, SIZE, _targets(cells))
    if not done:
        rows.append([("🗺 Моя карта", "?map"), ("⚓ Мой флот", "?fleet")])
    status = state["log"]
    if not done:
        status += f" Стреляет {SEAT[shooter]}."
    return View(
        status,
        rows,
        grid(cells, SIZE),
        [
            f"Огонь по флоту {SEAT[1 - shooter]}",
            f"На плаву   ① {_afloat(state, 0)}   ② {_afloat(state, 1)}",
            f"Выстрелов   ① {len(state['shots'][0])}   ② {len(state['shots'][1])}",
        ],
        coords="ru",
    )


def defense(state: State, player: int) -> View:
    """Private projection for one seat. Never send through the shared media endpoint."""
    require_seat(player)
    hits = set(state["shots"][1 - player])
    cells = ["•" if pos in hits else "" for pos in SQUARES]
    for ship in state["ships"][player]:
        for pos in ship:
            cells[pos] = "💥" if pos in hits else "🟩⚓"
    return View(
        "", grid=grid(cells, SIZE), lines=["⚓ Целая палуба    💥 Попадание    • Мимо"], coords="ru"
    )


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
            f"Ваш флот {SEAT[player]} · А Б В Г Д Е",
            *[f"{n}  {''.join(row)}" for n, row in enumerate(grid(cells, SIZE), 1)],
            "⬜ корабль  💥 удар  🔹 мимо",
            "   /   ".join(ships),
        ]
    )


GAME = Game(
    "fleet",
    "Морской бой",
    "⚓",
    "duel",
    "Найди три корабля соперника раньше, чем он найдёт твои.",
    "Бот поставит каждому 3 корабля длиной 3, 2 и 1 клетка. Они не касаются даже углами. "
    "Нажми координату для выстрела. 💥 Попадание и ☠️ потопление дают ещё ход. После промаха "
    "стреляет соперник, поле переключается на его выстрелы. Точки — промахи и заведомо пустые "
    "клетки. «Моя карта» покажет твои корабли, «Мой флот» — их координаты. Оба видны только тебе. "
    "Потопи все корабли соперника первым.",
    new,
    view,
    play,
    secret,
)
