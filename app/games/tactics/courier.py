"""Simultaneous route choices on a wraparound map."""

from app.games.duels.common import available, scores, simultaneous, submit
from app.locales.resources import compose, source
from app.model import Game, Invalid, State, View

from .field import DIRECTIONS, RNG, SEAT, address, grid, private, winner

SIZE = 5
LIMIT = 12
GOALS = (0, 4, 20, 24)
ACTIONS = {key * distance for key in DIRECTIONS for distance in (1, 2)}
TARGETS = ("🔵", "🟠")


def new() -> State:
    first = RNG.choice([4, 24])
    return {
        **simultaneous(),
        "pos": [11, 13],
        "goals": [first, 24 - first],
        "scores": [0, 0],
    }


def _move(pos: int, action: str) -> int:
    dy, dx = {"n": (-1, 0), "e": (0, 1), "s": (1, 0), "w": (0, -1)}[action[0]]
    row, col = divmod(pos, SIZE)
    y = (row + len(action) * dy) % SIZE
    x = (col + len(action) * dx) % SIZE
    return y * SIZE + x


def _route(move: str, landing: int) -> str:
    return f"{DIRECTIONS[move[0]]} {len(move)} · {address(landing, SIZE)}"


def _new_goals(goals: list[int], delivered: list[int]) -> list[int]:
    # Draw together. Sequential assignment let only the second courier receive
    # the other's former destination after a simultaneous delivery.
    first, second = [
        [g for g in GOALS if g != goal] if p in delivered else [goal] for p, goal in enumerate(goals)
    ]
    return RNG.choice([[a, b] for a in first for b in second if a != b])


def play(s: State, player: int, action: str) -> None:
    available(s, player)
    if action not in ACTIONS:
        raise Invalid(source("tactics.courier.pick_a_direction_and_distance"))
    actions = submit(s, player, action)
    if actions is None:
        return

    s["pos"] = [_move(pos, move) for pos, move in zip(s["pos"], actions, strict=True)]
    goals = s["goals"]
    routes = [f"{SEAT[p]} {_route(move, s['pos'][p])}" for p, move in enumerate(actions)]
    notes = ["   ".join(routes)]
    if s["pos"][0] == s["pos"][1]:
        goals.reverse()
        notes.append(source("tactics.courier.collision_your_destinations_have_swapped"))
    delivered = [p for p in (0, 1) if s["pos"][p] == goals[p]]
    for p in delivered:
        s["scores"][p] += 1
        notes.append(
            compose("tactics_courier.play_line").format(value1=SEAT[p], value2=address(goals[p], SIZE))
        )
    if max(s["scores"]) == 2 or s["rounds"] == LIMIT:
        s["result"] = winner(s["scores"])
    elif delivered:
        s["goals"] = _new_goals(goals, delivered)
    s["last"] = "\n".join(notes)


def secret(s: State, player: int, action: str) -> str:
    private(player, action, "?route")
    pos, target = s["pos"][player], s["goals"][player]
    route = compose("tactics_courier.secret_line").format(
        value1=address(pos, SIZE), value2=address(target, SIZE)
    )
    move = s["pending"][player]
    if move is not None:
        return compose("tactics_courier.secret_line_2").format(
            route=route, value2=_route(move, _move(pos, move))
        )
    destinations = [
        f"{arrow}  {address(_move(pos, key), SIZE)}  /  {address(_move(pos, key * 2), SIZE)}"
        for key, arrow in DIRECTIONS.items()
    ]
    return "\n".join(
        [
            route,
            source("tactics.courier.1_step_2_steps"),
            *destinations,
            source("tactics.courier.edges_wrap_around"),
        ]
    )


def view(s: State) -> View:
    cells = [""] * (SIZE * SIZE)
    for p in (0, 1):
        cells[s["pos"][p]] = SEAT[p]
    if s["pos"][0] == s["pos"][1]:
        cells[s["pos"][0]] = "🤝"
    # Keep a destination visible under a courier, even on a collision.
    for p, goal in enumerate(s["goals"]):
        cells[goal] += TARGETS[p]
    rows = [
        [(f"{arrow} {distance}", key * distance) for key, arrow in DIRECTIONS.items()]
        for distance in (1, 2)
    ]
    rows.append([(compose("tactics_courier.view"), "?route")])
    done = "result" in s
    notes = [s["last"] or source("tactics.courier.who_can_deliver_2_orders")]
    if not done:
        if any(goal in s["pos"] for goal in s["goals"]):
            notes.append(
                source("tactics.courier.destinations")
                + "   ".join(f"{TARGETS[p]} {address(goal, SIZE)}" for p, goal in enumerate(s["goals"]))
            )
        notes.append(compose("tactics_courier.view_2"))
    return View(
        "\n".join(notes),
        [] if done else rows,
        grid(cells, SIZE),
        [
            compose("tactics_courier.view_line").format(value1=s["rounds"] + (not done), LIMIT=LIMIT),
            *[
                f"{SEAT[p]} {address(s['pos'][p], SIZE)} → {TARGETS[p]} {address(s['goals'][p], SIZE)}"
                for p in (0, 1)
            ],
            compose("tactics_courier.view_3") + scores(s),
        ],
        coords="ru",
    )


GAME = Game(
    "courier",
    source("games.tactics.courier.title"),
    "🚲",
    "duel",
    source("games.tactics.courier.summary"),
    source("games.tactics.courier.rules"),
    new,
    view,
    play,
    secret,
)
