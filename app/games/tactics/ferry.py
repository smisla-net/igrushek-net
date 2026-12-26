"""Five departures for two captains. Everyone gets fresh passengers every round."""

from app.games.duels.common import available, prompt, scores, simultaneous, submit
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
        raise Invalid("Выберите паром и число пассажиров.")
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
        status = f"+{points}" if fit else "перегруз"
        log.append(f"{SEAT[p]} {NAMES[boat]} · {count} чел. · {status}")
    s["last"] = "     ".join(log)
    if s["rounds"] == WAVES:
        s["result"] = winner(s["scores"])
    else:
        s["space"] = _capacity()


def secret(s: State, player: int, action: str) -> str:
    private(player, action, "?ticket")
    order = s["pending"][player]
    if order is None:
        return "Билет ещё не выбран. Три пассажира на пароме Б принесут 6 очков, если хватит мест."
    boat, count = _tickets(s)[order]
    return f"Паром {NAMES[boat]}, пассажиров — {count}. При успешной посадке +{count * FARES[boat]}."


def view(s: State) -> View:
    done = "result" in s
    rows = []
    if not done:
        for boat, name in enumerate(NAMES):
            rows.append(
                [(f"{name} · {n} чел.", f"b{boat}{n}") for n in range(1, min(s["space"][boat], 3) + 1)]
            )
        rows.append([("🎫 Мой билет", "?ticket")])
    status = "\n".join(filter(None, (s["last"], prompt(s, "Выберите паром и число пассажиров."))))
    return View(
        status,
        rows,
        [[name, str(s["space"][i]), f"×{FARES[i]}"] for i, name in enumerate(NAMES)],
        [
            f"Рейс {s['rounds'] + (not done)}/{WAVES}",
            "Паром · Места · Очки",
            scores(s),
        ],
    )


GAME = Game(
    "ferry",
    "Последний паром",
    "⛴",
    "duel",
    "Рискни ради дорогих билетов или вези пассажиров тихим рейсом.",
    "Пройдите 5 рейсов. На каждом тайно выберите паром и от 1 до 3 новых пассажиров. В таблице "
    "— паром, его вместимость и очки за каждого пассажира. Если вы вдвоём отправили на один "
    "паром больше людей, чем мест, оба останетесь без очков за рейс. Иначе каждый получает свой "
    "доход. Следите за количеством мест, оно меняется! Побеждает самый богатый капитан.",
    new,
    view,
    play,
    secret,
)
