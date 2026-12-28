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


def _step(start: int, end: int) -> str:
    return f"{address(start, SIZE)} → {address(end, SIZE)}"


def _end_round(s: State, found: bool) -> None:
    moves = len(s["path"]) - 1
    seeker = 1 - s["owner"]
    # Positive scores rank finds by speed, negative scores rank misses by distance.
    distance = _distance(s["path"][-1], s["treasure"])
    s["scores"][seeker] = BUDGET + 1 - moves if found else -distance
    cell = address(s["treasure"], SIZE)
    s["log"] = (
        f"{SEAT[seeker]} нашёл клад в {cell} {_score(s['scores'][seeker])}!"
        if found
        else f"Клад был в {cell}. До него осталось {distance} кл."
    )
    if s["owner"] == 0:
        s.update(_round(1))
    else:
        s["phase"] = "done"
        s["result"] = winner(s["scores"])


def play(s: State, player: int, action: str) -> None:
    active(s, player)
    if s["phase"] == "hide":
        target = choose(action, SPOTS)
        prefix = f"Первый поиск · {s['log']}\n" if s["owner"] else ""
        s.update(treasure=target, phase="walk", turn=1 - player, log=prefix + "Клад спрятан.")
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
        return "Сначала спрячь клад в любой клетке, кроме центра."
    if s["owner"] == player:
        target = address(s["treasure"], SIZE)
        info = f"Клад в {target}."
        if len(s["path"]) < BUDGET or s["phase"] == "hint":
            info += " Обман уже использован." if s["lied"] else " Можно один раз обмануть."
        if s["phase"] == "hint":
            info += f"\nЧестная подсказка · «{_clue(_warmer(s))}»."
        return info
    trail = [
        f"{_step(start, end)} · {_clue(warm)}"
        for start, end, warm in zip(s["path"], s["path"][1:], s["clues"], strict=False)
    ]
    return "\n".join(["Старт в В3", *trail, "Одна из подсказок может быть ложной."])


def _score(value: int | None) -> str:
    if value is None:
        return "·"
    if value <= 0:
        return f"осталось {-value} кл." if value else "мимо"
    count = BUDGET + 1 - value
    return f"за {count} " + ("шаг" if count == 1 else "шага" if count < 5 else "шагов")


def view(s: State) -> View:
    pos = s["path"][-1]
    cells = [""] * (SIZE * SIZE)
    for old, warm in zip(s["path"][1:], s["clues"], strict=False):
        cells[old] = "🔥" if warm else "❄️"
    cells[pos] = "🧭"
    rows = []
    if s["phase"] == "hide":
        for spot in SPOTS:
            cells[spot] = "·"
        rows = keyboard(cells, SIZE, SPOTS)
        intro = s["log"] + " Теперь поменяйтесь ролями." if s["log"] else "Сначала спрячь клад."
        status = f"{intro}\nНажми на любую точку. У соперника будет 5 шагов, чтобы найти тайник."
    elif s["phase"] == "walk":
        rows = [
            [(f"{DIRECTIONS[key]} {address(cell, SIZE)}", key) for key, cell in steps(pos, SIZE).items()]
        ]
        clue = s["log"]
        if s["clues"]:
            warm = s["clues"][-1]
            icon = "🔥" if warm else "❄️"
            clue = f"{_step(*s['path'][-2:])} · {icon} {_clue(warm)}"
        last = len(s["path"]) == BUDGET
        status = (
            f"{clue}\n{'Последний шаг! ' if last else ''}Выбери стрелкой, куда идти из {address(pos, SIZE)}.\n"
            "🔥 Ближе к кладу, ❄️ дальше. Нажми «Мой дневник». Одна подсказка может быть ложной."
        )
    elif s["phase"] == "hint":
        # Keep both buttons after a lie. Only a private alert can reveal a spent lie.
        status = (
            f"Шаг искателя · {_step(*s['path'][-2:])}\nНажми «Мой дневник», чтобы узнать честную подсказку.\n"
            "Выбери «Сказать правду» или «Обмануть». Обман разрешён раз за раунд."
        )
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
    "Теплее, холоднее",
    "🧭",
    "duel",
    "Найди клад за 5 шагов. Соперник может соврать один раз.",
    "① прячет клад, ② ищет из центра за 5 шагов. Двигайся по сторонам клеток. После шага "
    "хозяин говорит «теплее», если путь стал короче, и «холоднее», если длиннее. Раз за раунд "
    "он может обмануть. «Мой дневник» покажет искателю подсказки, а хозяину координаты клада. "
    "Затем роли меняются. Кто нашёл клад быстрее, побеждает. Если оба промахнулись, выигрывает "
    "тот, кто закончил ближе к кладу по числу шагов. При равенстве ничья.",
    new,
    view,
    play,
    secret,
)
