"""Sealed choices for gestures, ammunition, auctions and tug of war."""

from secrets import SystemRandom

from app.model import Game, Invalid, State, View

from .common import (
    SEAT,
    available,
    check,
    numbered,
    reject,
    round_view,
    scores,
    simultaneous,
    submit,
    winner,
)

RNG = SystemRandom()


def _choosing(s: State) -> list[int]:
    """Show a move only if at least one remaining voter can still make it."""
    return [p for p, move in enumerate(s["pending"]) if move is None]


def gestures(extended: bool) -> Game:
    if extended:
        options = ("🔥 Огонь", "💧 Вода", "🌿 Лес", "❄️ Лёд", "🪨 Камень")
        beats = ((2, 3), (0, 4), (1, 4), (1, 2), (0, 3))
        key, title, icon = "elements", "Пять стихий", "🌿"
        summary = "Выбери стихию тайно. Огонь побеждает лес и лёд."
    else:
        options = ("✊ Камень", "✂️ Ножницы", "✋ Бумага")
        beats = ((1,), (2,), (0,))
        key, title, icon = "rps", "Камень, ножницы, бумага", "✊"
        summary = "Выберите жесты тайно. Кто первым наберёт 3 очка?"

    icons = [opt.split()[0] for opt in options]
    choices = [(label, str(i)) for i, label in enumerate(options)]
    legend = "\n".join(
        f"• {label}  →  {'  '.join(icons[i] for i in edges)}"
        for label, edges in zip(options, beats, strict=True)
    )

    def new():
        return dict(simultaneous(), scores=[0, 0], history=[])

    def play(s, p, action):
        available(s, p)
        index = numbered(action, range(len(options)))
        if (moves := submit(s, p, index)) is None:
            return
        a, b = moves
        event = "ничья"
        if a != b:
            leader = 0 if b in beats[a] else 1
            s["scores"][leader] += 1
            event = f"очко у {SEAT[leader]}"
        s["last"] = f"① {options[a]}  ·  ② {options[b]}  ·  {event}"
        s["history"].append(moves)
        if max(s["scores"]) >= 3 or s["rounds"] >= 9:
            s["result"] = winner(*s["scores"])

    def view(s):
        rows = [choices[:3]]
        if extended:
            rows += [choices[3:], [("Кто кого побеждает?", "?beats")]]
        recent = s["history"][-5:]
        grid = (
            [
                [SEAT[p]]
                + [
                    ("🟩" if moves[1 - p] in beats[moves[p]] else "") + icons[moves[p]]
                    for moves in recent
                ]
                for p in (0, 1)
            ]
            if recent
            else [icons]
        )
        if not recent:
            hint = (
                "Нажми на стихию. Огонь побеждает лес и лёд. Все пары покажет кнопка «Кто кого побеждает?»"
                if extended
                else "Нажми на жест. Камень бьёт ножницы, ножницы режут бумагу, бумага накрывает камень."
            )
            hint += "\nОба выбора откроются вместе. Набери 3 очка первым."
        else:
            hint = (
                "Нажми на стихию. Подсказку покажет кнопка «Кто кого побеждает?»"
                if extended
                else "Нажми на жест. Оба выбора откроются вместе."
            )
            if s["rounds"] == 8:
                hint = "Последний раунд. Выбери тайно. Победит тот, у кого больше очков."
        return round_view(s, 9, rows, hint, grid=grid, lines=[f"Очки  {scores(s)}", "До 3 очков"])

    def secret(s, p, action):
        check(s, p)
        if action != "?beats":
            reject()
        return "Стихия слева побеждает обе справа.\n" + legend

    return Game(
        key,
        title,
        icon,
        "duel",
        summary,
        "Оба выбирают тайно. Победитель раунда получает очко. Совпали? Никто не получает очко. "
        "Кто первым наберёт 3 очка, победит. После 9 раундов сравним счёт.\n\n"
        "Знак слева побеждает всё справа.\n" + legend,
        new,
        view,
        play,
        secret if extended else None,
    )


RPS = gestures(False)
ELEMENTS = gestures(True)


def _bullets_new() -> State:
    return dict(simultaneous(), ammo=[0, 0], shields=[False, False])


def _bullets_play(s: State, p: int, action: str) -> None:
    available(s, p)
    if action == "load":
        if s["ammo"][p] == 3:
            raise Invalid("Уже 3 патрона. Нажми «Огонь», чтобы потратить один.")
    elif action == "shoot":
        if not s["ammo"][p]:
            raise Invalid("Нет патронов. Нажми «Заряд», чтобы получить один.")
    elif action == "guard":
        if s["shields"][p]:
            raise Invalid("Щит был в прошлом раунде. Он вернётся через ход.")
    else:
        reject()

    if (moves := submit(s, p, action)) is None:
        return
    labels = {"load": "➕ заряд", "shoot": "💥 огонь", "guard": "🛡 щит"}
    last = f"① {labels[moves[0]]}  ·  ② {labels[moves[1]]}"
    for i, move in enumerate(moves):
        s["shields"][i] = move == "guard"
        if move == "load":
            s["ammo"][i] += 1
        elif move == "shoot":
            s["ammo"][i] -= 1
            if moves[1 - i] == "load":
                s["result"] = i
                last += f"  ·  {SEAT[i]} попал во время зарядки!"
    if "shoot" in moves and "result" not in s:
        last += "  ·  Щит спас!" if "guard" in moves else "  ·  Пули столкнулись!"
    s["last"] = last
    if s["rounds"] >= 12 and "result" not in s:
        s["result"] = 2


def _bullets_view(s: State) -> View:
    grid = [[SEAT[p]] + ["🟡" if i < s["ammo"][p] else "" for i in range(3)] for p in (0, 1)]
    seats = _choosing(s)
    options = []
    if any(s["ammo"][p] < 3 for p in seats):
        options.append(("➕ Заряд", "load"))
    if any(s["ammo"][p] for p in seats):
        options.append(("💥 Огонь", "shoot"))
    if any(not s["shields"][p] for p in seats):
        options.append(("🛡 Щит", "guard"))
    resting = " ".join(SEAT[p] for p in (0, 1) if s["shields"][p])
    lines = ["Патроны"]
    if resting and "result" not in s:
        lines.append(f"Щит недоступен у {resting}")
    tip = "«Огонь» побеждает «Заряд». «Щит» спасает от выстрела. Выбери действие."
    if not s["rounds"]:
        tip = (
            "Нажми «Заряд», чтобы получить патрон. В следующем раунде появится «Огонь».\n"
            "Победишь, если выстрелишь, пока соперник заряжается. Щит спасает от выстрела."
        )
    elif len(options) == 1:
        tip = f"Доступно только одно действие. Нажми «{options[0][0]}»."
    elif not any(s["ammo"][p] for p in seats):
        tip = "Нажми «Заряд», чтобы получить патрон. Щит нельзя брать дважды подряд."
    elif all(s["ammo"][p] == 3 for p in seats):
        tip = "Все патроны на месте. Стреляй или прикройся щитом."
    view = round_view(s, 12, [options], tip, grid=grid, lines=lines)
    if s.get("result") == 2:
        view.status += "\nНикто не попал за 12 раундов."
    return view


BULLETS = Game(
    "bullets",
    "Три патрона",
    "💥",
    "duel",
    "Заряди патрон и поймай соперника на перезарядке.",
    "Каждый тайно выбирает одно действие.\n➕ Заряд даёт один патрон. Запас до трёх.\n"
    "💥 Огонь тратит патрон. Попади в момент зарядки и выиграй. Два выстрела гасят друг друга.\n"
    "🛡 Щит спасает от выстрела. Нельзя "
    "поднимать дважды подряд.\nПосле 12 раундов без попадания будет ничья.",
    _bullets_new,
    _bullets_view,
    _bullets_play,
)


_LOTS = ("Амулет", "Ваза", "Компас", "Кубок", "Кольцо", "Картина", "Маска", "Корона", "Часы", "Самоцвет")
_BIDS = (0, 1, 2, 3, 5, 8, 10, 12, 15, 20, 25, 30, 40, 50, 75, 100)


def _auction_new() -> State:
    return dict(
        simultaneous(),
        scores=[0, 0],
        cash=[100, 100],
        awards=[],
        lots=RNG.sample(_LOTS, 7),
        values=RNG.sample(range(3, 15), 7),
    )


def _auction_play(s: State, p: int, action: str) -> None:
    available(s, p)
    if action == "all":
        bid = s["cash"][p]
    else:
        bid = numbered(action, range(101))
        if bid not in _BIDS:
            reject()
        if bid > s["cash"][p]:
            raise Invalid(f"Осталось монет · {s['cash'][p]}. Выбери меньшую ставку или 0.")
    if (offers := submit(s, p, bid)) is None:
        return
    lot = s["rounds"] - 1
    lead = winner(*offers)
    s["awards"].append(lead)
    awarded = "ничья, никто не платит"
    if lead != 2:
        s["cash"][lead] -= offers[lead]
        s["scores"][lead] += s["values"][lot]
        awarded = f"{SEAT[lead]} +{s['values'][lot]}"
    s["last"] = f"{s['lots'][lot]} · ставки ① {offers[0]} и ② {offers[1]} · {awarded}"
    if s["rounds"] == len(s["lots"]) or not any(s["cash"]):
        s["result"] = winner(*s["scores"])
        if s["result"] == 2:
            s["result"] = winner(*s["cash"])


def _auction_view(s: State) -> View:
    limit = max(s["cash"][p] for p in _choosing(s))
    bids = [(str(n), str(n)) for n in _BIDS if n <= limit]
    rows = [bids[i : i + 4] for i in range(0, len(bids), 4)]
    if limit:
        rows.append([("Все мои монеты", "all")])
    n = s["rounds"]
    cash = f"Монеты  ① {s['cash'][0]}  ·  ② {s['cash'][1]}"
    lines = [f"Очки  {scores(s)}", cash]
    message = ""
    marks = ("🟩①", "🟦②", "⬜×")
    grid = [[marks[owner] for owner in s["awards"]]]
    if "result" not in s:
        value = s["values"][n]
        noun = "очка" if value in (3, 4) else "очков"
        lot = f"{s['lots'][n]} · {value} {noun}"
        lines.insert(0, lot)
        grid[0].append("🟨" + str(value))
        if not limit:
            message = "Монеты закончились. Нажми 0, чтобы пропустить лот."
        elif not n:
            message = (
                "Нажми сумму тайной ставки или 0 для пропуска. Кто поставит больше, заплатит и получит очки.\n"
                "Набери больше очков за 7 лотов."
            )
        else:
            message = "Выбери сумму тайной ставки. Чтобы пропустить лот, нажми 0."
    grid[0].extend([""] * (len(s["lots"]) - len(grid[0])))
    view = round_view(s, len(s["lots"]), rows, message, lines=lines, grid=grid)
    if "result" not in s:
        view.status = f"{lot}  ·  {cash}\n{view.status}"
    elif s["scores"][0] == s["scores"][1]:
        view.status += f"\nОчки поровну, сравниваем остаток. {cash}"
    return view


AUCTION = Game(
    "auction",
    "Тайный аукцион",
    "🪙",
    "duel",
    "Раздели 100 монет между ставками. Кто соберёт больше очков?",
    "У каждого 100 игровых монет на 7 лотов. Кто тайно поставил больше, платит и забирает очки "
    "лота. При равных ставках лот сгорает. Ноль пропускает торги. Когда лоты закончились или "
    "оба потратили все монеты, сравниваем очки. При равенстве решает остаток монет.",
    _auction_new,
    _auction_view,
    _auction_play,
)


def _tug_new() -> State:
    return dict(simultaneous(), energy=[15, 15], position=0)


def _tug_play(s: State, p: int, action: str) -> None:
    available(s, p)
    strength = numbered(action, range(6))
    if strength > s["energy"][p]:
        raise Invalid(f"Запас сил · {s['energy'][p]}. Выбери меньше или нажми 0.")
    if (moves := submit(s, p, strength)) is None:
        return
    for i in (0, 1):
        s["energy"][i] -= moves[i]
    stronger = winner(*moves)
    s["position"] += (-1, 1, 0)[stronger]
    direction = ("← к ①", "к ② →", "флаг остался на месте")[stronger]
    s["last"] = f"Усилие ① {moves[0]}  ·  ② {moves[1]}  ·  {direction}"
    if abs(s["position"]) == 3 or s["rounds"] == 7 or not any(s["energy"]):
        s["result"] = winner(-s["position"], s["position"])


def _tug_view(s: State) -> View:
    rope = [
        ("🟩" if x < 0 else "🟦" if x > 0 else "") + ("🚩" if x == s["position"] else "━")
        for x in range(-3, 4)
    ]
    energy = f"Силы  ① {s['energy'][0]}  ·  ② {s['energy'][1]}"
    limit = min(5, max(s["energy"][p] for p in _choosing(s)))
    rows = [[(str(n), str(n)) for n in range(limit + 1)]]
    if not limit:
        instruction = "Сил не осталось. Нажми 0."
    elif not s["rounds"]:
        instruction = (
            "Тайно выбери, сколько сил потратить. Флаг шагнёт к тому, кто потратит больше.\n"
            "Дотяни флаг до своего края или удержи на своей стороне до конца."
        )
    else:
        instruction = "Выбери, сколько сил потратить. Флаг сдвинется к тому, кто потратит больше."
    view = round_view(
        s,
        7,
        rows,
        instruction,
        grid=[rope],
        lines=[energy, "① слева   ·   ② справа"],
    )
    view.status = f"{energy}\n{view.status}"
    if "result" in s:
        view.status += (
            "\nФлаг в центре." if not s["position"] else f"\nФлаг на стороне {SEAT[s['result']]}."
        )
    return view


TUG = Game(
    "tug",
    "Перетяни флаг",
    "🚩",
    "duel",
    "Тяни флаг к себе. Хватит ли сил на все 7 раундов?",
    "У каждого 15 сил. Тайно трать от 0 до 5 за раунд. Силы не возвращаются. Флаг идёт на клетку к тому, кто потратил "
    "больше. ① тянет влево, ② вправо. Дотяни до края или удержи на своей половине к концу "
    "7 раундов. Если силы кончились у обоих, игра завершается раньше. Флаг в центре даёт ничью.",
    _tug_new,
    _tug_view,
    _tug_play,
)
