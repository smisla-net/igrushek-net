"""A private fleet per player. Public rendering knows only revealed shots."""

from app.locales.resources import compose, source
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
        result = compose("tactics_fleet.play")
        state["turn"] = 1 - player
    elif set(shots).issuperset(ship):
        result = compose("tactics_fleet.play_2")
        if not _afloat(state, 1 - player):
            state["result"] = player
            result = compose("tactics_fleet.play_3")
    else:
        result = compose("tactics_fleet.play_4")
    state["log"] = f"{SEAT[player]} {address(pos, SIZE)} · {result}"


def last_shot(state: State) -> str:
    # Older saved matches appended a field switch to the last miss.
    return state["log"].partition(compose("tactics_fleet.last_shot"))[0].replace(" — ", " · ")


def view(state: State) -> View:
    shooter = state["turn"]
    cells = _radar(state, shooter)
    done = "result" in state
    if done:
        cells = ["" if cell == "·" else cell for cell in cells]
    rows = [] if done else keyboard(cells, SIZE, _targets(cells))
    if not done:
        rows.append(
            [(compose("tactics_fleet.view"), "?map"), (compose("tactics_fleet.view_2"), "?fleet")]
        )
    last = last_shot(state)
    target = compose("tactics_fleet.view_line").format(value1=SEAT[shooter], value2=SEAT[1 - shooter])
    status = compose("tactics_fleet.view_line_2").format(target=target)
    if last:
        status = compose("tactics_fleet.view_line_3").format(last=last, status=status)
    if not done:
        if not any(state["shots"]):
            status += compose("tactics_fleet.view_3")
        elif state["shots"][shooter] and cells[state["shots"][shooter][-1]] in ("💥", "☠️"):
            status += compose("tactics_fleet.view_4")
        else:
            status += compose("tactics_fleet.view_5")
    return View(
        status,
        rows,
        grid(cells, SIZE),
        [
            target.capitalize(),
            *([last] if last else []),
            compose("tactics_fleet.view_line_4").format(
                value1=_afloat(state, 0), value2=_afloat(state, 1)
            ),
            compose("tactics_fleet.view_line_5").format(
                value1=len(state["shots"][0]), value2=len(state["shots"][1])
            ),
        ],
        coords="ru",
    )


def shot_chart(state: State, shooter: int) -> list[list[str]]:
    """A finished player's shots. Even after surrender never disclose an intact hull."""
    require_seat(shooter)
    if "result" not in state:
        raise ValueError("Only a completed game has a second public chart")
    return grid(["" if cell == "·" else cell for cell in _radar(state, shooter)], SIZE)


def defense(state: State, player: int) -> View:
    """Private projection for one seat. Never send through the shared media endpoint."""
    require_seat(player)
    hits = set(state["shots"][1 - player])
    cells = ["🔹" if pos in hits else "" for pos in SQUARES]
    for ship in state["ships"][player]:
        for pos in ship:
            cells[pos] = "💥" if pos in hits else "🟩⚓"
    lines = [compose("tactics_fleet.defense_line").format(value1=SEAT[1 - player])]
    if hits:
        pos = state["shots"][1 - player][-1]
        hull = next((ship for ship in state["ships"][player] if pos in ship), None)
        result = compose("tactics_fleet.defense")
        if hull:
            result = (
                compose("tactics_fleet.defense_2")
                if hits.issuperset(hull)
                else compose("tactics_fleet.defense_3")
            )
        lines.append(
            compose("tactics_fleet.defense_line_2").format(value1=address(pos, SIZE), result=result)
        )
    lines.append(source("tactics.fleet.intact_hit_miss"))
    return View("", grid=grid(cells, SIZE), lines=lines, coords="ru")


def secret(state: State, player: int, action: str) -> str:
    private(player, action, "?map" if action == "?map" else "?fleet")
    shots = set(state["shots"][1 - player])
    own = state["ships"][player]
    # The protected map has a true coordinate grid. Alerts have no fixed-width
    # font, so each hull and every miss gets its own unambiguous square names.
    occupied = {pos for ship in own for pos in ship}
    lines = [source("tactics.fleet.s_shots_at_you").format(p=SEAT[1 - player])]
    for ship in own:
        coordinates = " ".join(address(pos, SIZE) + ("×" if pos in shots else "") for pos in ship)
        lines.append(f"⚓ {coordinates}")
    misses = sorted(shots - occupied)
    lines.append(source("tactics.fleet.ship_hit_miss").format(n=len(shots & occupied), m=len(misses)))
    for start in range(0, len(misses), SIZE):
        lines.append("🔹 " + " ".join(address(pos, SIZE) for pos in misses[start : start + SIZE]))
    return "\n".join(lines)


GAME = Game(
    "fleet",
    source("games.tactics.fleet.title"),
    "⚓",
    "duel",
    source("games.tactics.fleet.summary"),
    source("games.tactics.fleet.rules"),
    new,
    view,
    play,
    secret,
)
