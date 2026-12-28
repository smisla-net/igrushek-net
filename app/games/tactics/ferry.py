"""Five departures for two captains. Everyone gets fresh passengers every round."""

from app.games.duels.common import available, scores, simultaneous, submit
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
        log.append(f"{SEAT[p]} {NAMES[boat]} · {count} чел. · +{points}")
    recap = f"Рейс {s['rounds']}"
    for boat, total in enumerate(demand):
        if total > s["space"][boat]:
            recap += f" · перегруз на {NAMES[boat]}. Пассажиров {total}, мест {s['space'][boat]}."
    s["last"] = recap + "\n" + "    ".join(log)
    if s["rounds"] == WAVES:
        s["result"] = winner(s["scores"])
    else:
        s["space"] = _capacity()


def secret(s: State, player: int, action: str) -> str:
    private(player, action, "?ticket")
    order = s["pending"][player]
    if order is None:
        return (
            f"Билет ещё не выбран. На пароме Б сейчас {s['space'][1]} места. "
            "Три пассажира принесут 6 очков, если все поместятся."
        )
    boat, count = _tickets(s)[order]
    return f"Паром {NAMES[boat]} · {count} чел. Если все поместятся, получишь +{count * FARES[boat]}."


def view(s: State) -> View:
    done = "result" in s
    rows = []
    if not done:
        for boat, name in enumerate(NAMES):
            rows.append(
                [(f"{name} · {n} чел.", f"b{boat}{n}") for n in range(1, min(s["space"][boat], 3) + 1)]
            )
        rows.append([("🎫 Мой билет", "?ticket")])
    task = (
        f"⛴ Рейс {s['rounds'] + 1}/{WAVES}. Выберите паром и число пассажиров, например «Б · 3 чел.».\n"
        "Больше пассажиров дают больше очков. Если вместе займёте больше мест, чем есть, оба получите 0 за рейс."
    )
    status = "\n".join(filter(None, (s["last"], "" if done else task)))
    return View(
        status,
        rows,
        [[name, str(s["space"][i]), f"×{FARES[i]}"] for i, name in enumerate(NAMES)],
        [
            f"Рейс {s['rounds'] + (not done)}/{WAVES}",
            "Паром · Места · Очки за 1 чел.",
            scores(s),
        ],
    )


GAME = Game(
    "ferry",
    "Последний паром",
    "⛴",
    "duel",
    "Выбирай паром тайно. При перегрузе оба останетесь без очков.",
    "За 5 рейсов набери больше очков. Тайно выбери паром и от 1 до 3 новых пассажиров. "
    "В таблице указаны места и очки за человека. Например, «Б · 3 чел.» принесёт 3 × 2 = 6 очков. "
    "Если на одном пароме на двоих не хватит мест, оба получите 0 за рейс. "
    "Иначе каждый получает очки за своих пассажиров. В следующем рейсе число мест может измениться.",
    new,
    view,
    play,
    secret,
)
