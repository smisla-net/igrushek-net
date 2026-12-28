"""Coordinate a dig. Clues count every tomb, including those already excavated."""

from app.games.duels.common import available, simultaneous, submit
from app.locales.resources import compose, source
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
        s["last"] = compose("tactics_dig.play_line").format(value1=marked[0])
    elif marked:
        noun = compose("tactics_dig.play") if len(marked) == 1 else compose("tactics_dig.play_2")
        s["last"] = compose("tactics_dig.play_line_2").format(noun=noun, value2=" и ".join(marked))
    else:
        spots = compose("tactics_dig.play_3").join(address(i, SIZE) for i in visited)
        s["last"] = compose("tactics_dig.play_line_3").format(spots=spots)
    if len(s["opened"]) >= 2:
        s["result"] = 3
    elif len(s["opened"]) + DAYS - s["rounds"] < 2:
        s["result"] = 4
        s["last"] += (
            compose("tactics_dig.play_4") if s["rounds"] == DAYS else compose("tactics_dig.play_5")
        )


def task(s: State) -> str:
    """Use surveyed locations only. A joint blind pick can win even on the last day."""
    visible = sorted(set(s["survey"]).intersection(s["tombs"]).difference(s["opened"]))
    if visible:
        spots = ", ".join(address(i, SIZE) for i in visible)
        return compose("tactics_dig.task_line").format(spots=spots)
    if DAYS - s["rounds"] <= 2 - len(s["opened"]):
        return compose("tactics_dig.task")
    return compose("tactics_dig.task_2")


def secret(s: State, player: int, action: str) -> str:
    private(player, action, "?pick")
    spot = s["pending"][player]
    if spot is None:
        return compose("tactics_dig.secret") + task(s)
    return compose("tactics_dig.secret_line").format(value1=address(spot, SIZE))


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
        rows.append([(compose("tactics_dig.view"), "?pick")])
    intro = s["last"] or source("tactics.dig.open_any_2_of_the")
    status = intro if done else f"{intro}\n{task(s)}"
    return View(
        status,
        rows,
        grid(cells, SIZE),
        [
            compose("tactics_dig.view_line").format(value1=s["rounds"] + (not done), DAYS=DAYS),
            compose("tactics_dig.view_line_2").format(value1=len(s["opened"]), value2=len(s["tombs"])),
            source("tactics.dig.sealed_open") if done else compose("tactics_dig.view_2"),
        ],
        coords="ru",
    )


GAME = Game(
    "dig",
    source("games.tactics.dig.title"),
    "🏺",
    "coop",
    source("games.tactics.dig.summary"),
    source("games.tactics.dig.rules"),
    new,
    view,
    play,
    secret,
)
