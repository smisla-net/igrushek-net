"""Simultaneous route choices on a wraparound map."""

from app.games.duels.common import available, scores, simultaneous, submit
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
        raise Invalid("Выберите направление и расстояние.")
    actions = submit(s, player, action)
    if actions is None:
        return

    s["pos"] = [_move(pos, move) for pos, move in zip(s["pos"], actions, strict=True)]
    goals = s["goals"]
    routes = [f"{SEAT[p]} {_route(move, s['pos'][p])}" for p, move in enumerate(actions)]
    notes = ["   ".join(routes)]
    if s["pos"][0] == s["pos"][1]:
        goals.reverse()
        notes.append("Столкновение! Вы обменялись адресами доставки.")
    delivered = [p for p in (0, 1) if s["pos"][p] == goals[p]]
    for p in delivered:
        s["scores"][p] += 1
        notes.append(f"{SEAT[p]} Доставка в {address(goals[p], SIZE)}!")
    if max(s["scores"]) == 2 or s["rounds"] == LIMIT:
        s["result"] = winner(s["scores"])
    elif delivered:
        s["goals"] = _new_goals(goals, delivered)
    s["last"] = "\n".join(notes)


def secret(s: State, player: int, action: str) -> str:
    private(player, action, "?route")
    pos, target = s["pos"][player], s["goals"][player]
    route = f"Ты в {address(pos, SIZE)}. Доставь заказ в {address(target, SIZE)}."
    move = s["pending"][player]
    if move is not None:
        return f"{route}\nТвой выбор · {_route(move, _move(pos, move))}."
    destinations = [
        f"{arrow}  {address(_move(pos, key), SIZE)}  /  {address(_move(pos, key * 2), SIZE)}"
        for key, arrow in DIRECTIONS.items()
    ]
    return "\n".join([route, "1 клетка / 2 клетки", *destinations, "Края поля соединены."])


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
    rows.append([("🗺 Мой маршрут", "?route")])
    done = "result" in s
    notes = [s["last"] or "Кто первым доставит 2 заказа? У ① цель 🔵, у ② 🟠."]
    if not done:
        if any(goal in s["pos"] for goal in s["goals"]):
            notes.append(
                "Адреса · "
                + "   ".join(f"{TARGETS[p]} {address(goal, SIZE)}" for p, goal in enumerate(s["goals"]))
            )
        notes.append(
            "Выберите стрелку на 1 или 2 клетки. Чтобы проверить путь, нажмите «Мой маршрут».\n"
            "🔄 Если остановитесь на одной клетке, обменяетесь адресами."
        )
    return View(
        "\n".join(notes),
        [] if done else rows,
        grid(cells, SIZE),
        [
            f"Раунд {s['rounds'] + (not done)}/{LIMIT}",
            *[
                f"{SEAT[p]} {address(s['pos'][p], SIZE)} → {TARGETS[p]} {address(s['goals'][p], SIZE)}"
                for p in (0, 1)
            ],
            "Доставки  " + scores(s),
        ],
        coords="ru",
    )


GAME = Game(
    "courier",
    "Гонка курьеров",
    "🚲",
    "duel",
    "Доставь два заказа. При встрече курьеры меняются целями.",
    "Доставь два заказа в круг своего цвета. У ① цель 🔵, у ② 🟠. «Мой маршрут» покажет, "
    "куда ведёт каждая стрелка. Оба тайно выбирают шаг на 1 или 2 клетки. За краем поля "
    "ты появишься с другой стороны. Важна только конечная клетка. Если встретитесь на ней, "
    "сначала обменяетесь адресами, затем проверим доставку. После 12 раундов побеждает "
    "лидер по доставкам. При равенстве ничья.",
    new,
    view,
    play,
    secret,
)
