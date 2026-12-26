"""Two treasure hunts. Only the hider learns whether the lie is still available."""

from app.model import Game, Invalid, State, View

from .field import DIRECTIONS, SEAT, active, address, choose, grid, keyboard, private, steps, winner

SIZE = 5
CENTER = 12
BUDGET = 5
SPOTS = [pos for pos in range(SIZE * SIZE) if pos != CENTER]


def _round(owner: int) -> State:
    return {
        "owner": owner,
        "turn": owner,
        "phase": "hide",
        "path": [CENTER],
        "clues": [],
        "treasure": None,
        "lied": False,
    }


def new() -> State:
    return {**_round(0), "scores": [None, None], "log": ""}


def _distance(pos: int, target: int) -> int:
    return abs(pos // SIZE - target // SIZE) + abs(pos % SIZE - target % SIZE)


def _warmer(s: State) -> bool:
    prev, pos = s["path"][-2:]
    return _distance(pos, s["treasure"]) < _distance(prev, s["treasure"])


def _clue(warm: bool) -> str:
    return "теплее" if warm else "холоднее"


def _end_round(s: State, found: bool) -> None:
    moves = len(s["path"]) - 1
    seeker = 1 - s["owner"]
    # Positive scores rank finds by speed, negative scores rank misses by distance.
    distance = _distance(s["path"][-1], s["treasure"])
    s["scores"][seeker] = BUDGET + 1 - moves if found else -distance
    cell = address(s["treasure"], SIZE)
    s["log"] = f"{SEAT[seeker]} нашёл клад в {cell}!" if found else f"Клад был в {cell}."
    if s["owner"] == 0:
        s.update(_round(1))
    else:
        s["phase"] = "done"
        s["result"] = winner(s["scores"])


def play(s: State, player: int, action: str) -> None:
    active(s, player)
    if s["phase"] == "hide":
        target = choose(action, SPOTS)
        s.update(treasure=target, phase="walk", turn=1 - player, log="Клад спрятан.")
        return
    if s["phase"] == "walk":
        step = steps(s["path"][-1], SIZE).get(action)
        if step is None:
            raise Invalid("Идите на одну клетку по горизонтали или вертикали.")
        s["path"].append(step)
        if step == s["treasure"] or len(s["path"]) == BUDGET + 1:
            _end_round(s, step == s["treasure"])
        else:
            s.update(phase="hint", turn=s["owner"])
        return
    if action not in ("truth", "lie"):
        raise Invalid("Выберите, какую подсказку дать.")
    if action == "lie" and s["lied"]:
        raise Invalid("Вы уже обманули соперника в этом раунде.")
    warm = _warmer(s) != (action == "lie")
    s["clues"].append(warm)
    if action == "lie":
        s["lied"] = True
    s.update(log=_clue(warm).capitalize() + "!", phase="walk", turn=1 - player)


def secret(s: State, player: int, action: str) -> str:
    private(player, action, "?clue")
    if s["treasure"] is None:
        return "Сначала спрячьте клад в любой клетке, кроме центра."
    if s["owner"] == player:
        target = address(s["treasure"], SIZE)
        chance = "Обман уже использован." if s["lied"] else "Можно один раз обмануть."
        info = f"Клад в {target}. {chance}"
        if s["phase"] == "hint":
            info += f"\nЧестная подсказка — «{_clue(_warmer(s))}»."
        return info
    trail = [
        f"{address(pos, SIZE)} — {_clue(warm)}"
        for pos, warm in zip(s["path"][1:], s["clues"], strict=False)
    ]
    return "\n".join(["Старт в В3", *trail, "Одна из подсказок может быть ложной."])


def _score(value: int | None) -> str:
    if value is None:
        return "—"
    if value <= 0:
        return f"осталось {-value} кл." if value else "мимо"
    return f"за {BUDGET + 1 - value} ш."


def view(s: State) -> View:
    pos = s["path"][-1]
    cells = [""] * (SIZE * SIZE)
    for old, warm in zip(s["path"][1:], s["clues"], strict=False):
        cells[old] = "🔥" if warm else "❄️"
    cells[pos] = "🧭"
    label = SEAT[s["turn"]]
    rows = []
    if s["phase"] == "hide":
        rows = keyboard(cells, SIZE, SPOTS)
        status = (s["log"] + f" {label} Спрячьте клад, нажав на клетку.").strip()
    elif s["phase"] == "walk":
        rows = [
            [(f"{DIRECTIONS[key]} {address(cell, SIZE)}", key) for key, cell in steps(pos, SIZE).items()]
        ]
        status = f"{s['log']} {label} Сделайте шаг."
    elif s["phase"] == "hint":
        # Keep both buttons after a lie. Only a private alert can reveal a spent lie.
        status = f"{label} Дайте подсказку. «Мой дневник» покажет правду."
        rows = [[("Сказать правду", "truth"), ("Обмануть", "lie")]]
    else:
        status = s["log"]
        cells[s["treasure"]] = "🏆"
    if s["phase"] in ("walk", "hint"):
        rows.append([("📒 Мой дневник", "?clue")])
    return View(
        status,
        rows,
        grid(cells, SIZE),
        [
            f"Поиск {s['owner'] + 1}/2   {address(pos, SIZE)}",
            f"Пройдено шагов {len(s['path']) - 1}/{BUDGET}",
            f"Итог   ① {_score(s['scores'][0])}   ② {_score(s['scores'][1])}",
        ],
        coords="ru",
    )


GAME = Game(
    "trail",
    "Горячий след",
    "🧭",
    "duel",
    "Найди тайник за пять шагов. Одна подсказка может быть ложной.",
    "① прячет клад, ② ищет его из центра за 5 шагов. После шага хозяин тайника даёт подсказку. "
    "«Теплее» — путь до клада стал короче, «холоднее» — длиннее. Считаем шаги по сторонам клеток. "
    "Можно обмануть раз за раунд. «Мой дневник» хранит подсказки искателя и координаты для хозяина. Затем роли "
    "меняются. Кто нашёл клад за меньшее число шагов, побеждает. Если оба промахнулись, "
    "выиграет тот, кто остановился ближе. Равный результат — ничья.",
    new,
    view,
    play,
    secret,
)
