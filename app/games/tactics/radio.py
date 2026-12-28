"""An asymmetric co-op puzzle. Both roles see the route, neither sees the full hazards."""

from app.locales.resources import compose, source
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
        "log": source("tactics.radio.sail_from_6_to_port"),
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
        return compose("tactics_radio.course_report_line").format(cell=cell)
    if player == 0:
        return f"★ {cell} · " + (
            source("tactics.radio.mine_ask_to_change_course")
            if dest in s["mines"]
            else source("tactics.radio.clear_check_drift_with")
        )
    anchor = (
        compose("tactics_radio.course_report_line_2").format(cell=cell)
        if s["power"]
        else source("tactics.radio.no_anchors_left")
    )
    return compose("tactics_radio.course_report_line_3").format(
        cell=cell, value2=address(s["drift"][dest], SIZE), anchor=anchor
    )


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
                course or source("tactics.radio.mines_check_drift_with"),
                compose("tactics_radio.secret"),
                *[f"{n}  {''.join(row)}" for n, row in enumerate(grid(cells, SIZE), 1)],
                mines,
            ]
        )
    # The route solver can see every current. Give the team the same information
    # without giving the second operator any mine locations. Keep the text under
    # Telegram's alert limit, including when all four directions are available.
    arrows = ["⚓" if cell == PORT else direction(cell, dest) for cell, dest in enumerate(s["drift"])]
    report = [
        course or source("tactics.radio.drift_after_step"),
        compose("tactics_radio.secret"),
        *[f"{n}  {' '.join(row)}" for n, row in enumerate(grid(arrows, SIZE), 1)],
    ]
    if course:
        advice = (
            source("tactics.radio.tap_dock")
            if s["course"] == PORT
            else source("tactics.radio.check_both_with_you_can")
        )
        return "\n".join([*report, advice])
    anchor = (
        source("tactics.radio.anchor_stops_drift") if s["power"] else compose("tactics_radio.secret_2")
    )
    return "\n".join(report + landings(s) + [anchor])


def landings(s: State) -> list[str]:
    """Public to the current operator only, independent of all mine positions."""
    report = []
    for dest in NEIGHBORS[s["pos"]].values():
        mark = "★ " if dest == s["course"] else ""
        drift_to = compose("tactics_radio.landings") if dest == PORT else address(s["drift"][dest], SIZE)
        report.append(f"{mark}{_course_text(s, dest)} → {drift_to}")
    return report


def play(s: State, player: int, action: str) -> None:
    active(s, player)
    if player == 0:
        dest = NEIGHBORS[s["pos"]].get(action)
        if dest is None:
            raise Invalid(source("tactics.radio.pick_an_available_direction"))
        s.update(turn=1, course=dest)
        return

    if action == "back":
        s.update(turn=0, course=None, log=source("tactics.radio.course_canceled_no_move_or"))
        return
    if action not in ("drift", "anchor"):
        raise Invalid(source("tactics.radio.choose_how_to_move"))
    if action == "anchor" and s["course"] == PORT:
        raise Invalid(source("tactics.radio.no_drift_in_port_tap"))
    if action == "anchor" and not s["power"]:
        raise Invalid(source("tactics.radio.no_anchors_left_2"))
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
            s.update(
                result=4,
                log=" → ".join(log) + compose("tactics_radio.play_line").format(value1=_chart(s)),
            )
            return
        if cell == PORT:
            s.update(
                result=3,
                log=" → ".join(log)
                + compose("tactics_radio.play_line_2").format(value1=FUEL - s["fuel"], FUEL=FUEL),
            )
            return
    s["log"] = " → ".join(log) + (compose("tactics_radio.play") if action == "anchor" else ".")
    if not s["fuel"]:
        s["result"] = 4
        s["log"] += compose("tactics_radio.play_2")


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
                status += compose("tactics_radio.view")
            status += compose("tactics_radio.view_2")
            rows = [[(_course_text(s, cell), key) for key, cell in NEIGHBORS[s["pos"]].items()]]
        else:
            cells[s["course"]] = "🎯"
            dest = address(s["course"], SIZE)
            if s["course"] == PORT:
                status = compose("tactics_radio.view_3")
            else:
                status = compose("tactics_radio.view_line").format(dest=dest)
                if s["power"]:
                    status += compose("tactics_radio.view_line_2").format(dest=dest)
                else:
                    status += compose("tactics_radio.view_4")
                status += compose("tactics_radio.view_5")
            controls = [
                (
                    source("tactics.radio.dock")
                    if s["course"] == PORT
                    else source("tactics.radio.drift_2"),
                    "drift",
                )
            ]
            if s["power"] and s["course"] != PORT:
                controls.append((source("tactics.radio.drop_anchor"), "anchor"))
            rows = [controls, [(source("tactics.radio.change_course"), "back")]]
        rows.append([(compose("tactics_radio.view_6"), "?radar")])
    progress = (
        compose("tactics_radio.view_line_3").format(value1=FUEL - s["fuel"], FUEL=FUEL)
        if done
        else compose("tactics_radio.view_line_4").format(value1=s["fuel"])
    )
    return View(
        status,
        rows,
        grid(cells, SIZE),
        [
            compose("tactics_radio.view_line_5").format(value1=_chart(s)),
            compose("tactics_radio.view_line_6").format(progress=progress, value2=s["power"]),
            source("tactics.radio.mines_currents"),
        ],
        coords="ru",
    )


GAME = Game(
    "radio",
    source("games.tactics.radio.title"),
    "📡",
    "coop",
    source("games.tactics.radio.summary"),
    source("games.tactics.radio.rules"),
    new,
    view,
    play,
    secret,
)
