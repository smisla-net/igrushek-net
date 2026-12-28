"""Five departures for two captains. Everyone gets fresh passengers every round."""

from app.games.duels.common import available, scores, simultaneous, submit
from app.locales.resources import compose, source
from app.model import Game, Invalid, State, View

from .field import RNG, SEAT, private, winner

WAVES = 5
NAMES = "АБВ"
FARES = [3, 2, 1]


def _capacity() -> list[int]:
    return [RNG.choice([2, 3]), RNG.choice([3, 4]), RNG.choice([5, 6])]


def new() -> State:
    return {
        **simultaneous(),
        "scores": [0, 0],
        "space": _capacity(),
    }


def _tickets(s: State) -> dict[str, tuple[int, int]]:
    return {
        f"b{boat}{count}": (boat, count)
        for boat, capacity in enumerate(s["space"])
        for count in range(1, min(3, capacity) + 1)
    }


def play(s: State, player: int, action: str) -> None:
    available(s, player)
    tickets = _tickets(s)
    if action not in tickets:
        raise Invalid(source("tactics.ferry.choose_a_ferry_and_passenger"))
    orders = submit(s, player, action)
    if orders is None:
        return
    demand = [0, 0, 0]
    for code in orders:
        boat, count = tickets[code]
        demand[boat] += count
    log = []
    for p, code in enumerate(orders):
        boat, count = tickets[code]
        fit = demand[boat] <= s["space"][boat]
        points = count * FARES[boat] if fit else 0
        s["scores"][p] += points
        log.append(
            compose("tactics_ferry.play_line").format(
                value1=SEAT[p], value2=NAMES[boat], count=count, points=points
            )
        )
    recap = compose("tactics_ferry.play_line_2").format(value1=s["rounds"])
    for boat, total in enumerate(demand):
        if total > s["space"][boat]:
            recap += compose("tactics_ferry.play_line_3").format(
                value1=NAMES[boat], total=total, value3=s["space"][boat]
            )
    s["last"] = recap + "\n" + "    ".join(log)
    if s["rounds"] == WAVES:
        s["result"] = winner(s["scores"])
    else:
        s["space"] = _capacity()


def secret(s: State, player: int, action: str) -> str:
    private(player, action, "?ticket")
    order = s["pending"][player]
    if order is None:
        return compose("tactics_ferry.secret_line").format(value1=s["space"][1])
    boat, count = _tickets(s)[order]
    return compose("tactics_ferry.secret_line_2").format(
        value1=NAMES[boat], count=count, value3=count * FARES[boat]
    )


def view(s: State) -> View:
    done = "result" in s
    rows = []
    if not done:
        for boat, name in enumerate(NAMES):
            rows.append(
                [
                    (compose("tactics_ferry.view_line").format(name=name, n=n), f"b{boat}{n}")
                    for n in range(1, min(s["space"][boat], 3) + 1)
                ]
            )
        rows.append([(compose("tactics_ferry.view"), "?ticket")])
    task = compose("tactics_ferry.view_line_2").format(value1=s["rounds"] + 1, WAVES=WAVES)
    status = "\n".join(filter(None, (s["last"], "" if done else task)))
    return View(
        status,
        rows,
        [[name, str(s["space"][i]), f"×{FARES[i]}"] for i, name in enumerate(NAMES)],
        [
            compose("tactics_ferry.view_line_3").format(value1=s["rounds"] + (not done), WAVES=WAVES),
            source("tactics.ferry.ferry_seats_points_each"),
            scores(s),
        ],
    )


GAME = Game(
    "ferry",
    source("games.tactics.ferry.title"),
    "⛴",
    "duel",
    source("games.tactics.ferry.summary"),
    source("games.tactics.ferry.rules"),
    new,
    view,
    play,
    secret,
)
