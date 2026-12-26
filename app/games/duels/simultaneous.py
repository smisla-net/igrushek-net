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


def gestures(extended: bool) -> Game:
    if extended:
        options = ("🔥 Огонь", "💧 Вода", "🌿 Лес", "❄️ Лёд", "🪨 Камень")
        beats = ((2, 3), (0, 4), (1, 4), (1, 2), (0, 3))
        key, title, icon = "elements", "Пять стихий", "🌿"
        summary = "Пять знаков. Каждый сильнее двух других."
    else:
        options = ("✊ Камень", "✂️ Ножницы", "✋ Бумага")
        beats = ((1,), (2,), (0,))
        key, title, icon = "rps", "Камень, ножницы, бумага", "✊"
        summary = "Оба выбирают тайно. Кто первым наберёт три очка?"

    icons = [opt.split()[0] for opt in options]
    choices = [(label, str(i)) for i, label in enumerate(options)]
    legend = "\n".join(
        f"{label}  →  {'  '.join(icons[i] for i in edges)}"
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
        s["last"] = f"① {options[a]}  ·  ② {options[b]}  —  {event}"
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
        return round_view(
            s, 9, rows, "Выберите знак тайно.", grid=grid, lines=[f"Очки  {scores(s)}", "Цель — 3 очка"]
        )

    def secret(s, p, action):
        check(s, p)
        if action != "?beats":
            reject()
        return "Слева победитель, справа его цели.\n" + legend

    return Game(
        key,
        title,
        icon,
        "duel",
        summary,
        "Знаки обоих игроков откроются одновременно. "
        "Победа даёт очко, совпадение — ничью. Игра до трёх очков или девяти раундов. "
        "Стрелка указывает на более слабый знак.\n" + legend,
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
            raise Invalid("Уже три патрона. Выберите выстрел или щит.")
    elif action == "shoot":
        if not s["ammo"][p]:
            raise Invalid("Сначала зарядите патрон.")
    elif action == "guard":
        if s["shields"][p]:
            raise Invalid("Два щита подряд запрещены.")
    else:
        reject()

    if (moves := submit(s, p, action)) is None:
        return
    icons = {"load": "➕", "shoot": "💥", "guard": "🛡"}
    last = f"① {icons[moves[0]]}  ·  ② {icons[moves[1]]}"
    for i, move in enumerate(moves):
        s["shields"][i] = move == "guard"
        if move == "load":
            s["ammo"][i] += 1
        elif move == "shoot":
            s["ammo"][i] -= 1
            if moves[1 - i] == "load":
                s["result"] = i
                last += "  ·  Попадание!"
    if "shoot" in moves and "result" not in s:
        last += "  ·  Щит спас!" if "guard" in moves else "  ·  Пули столкнулись!"
    s["last"] = last
    if s["rounds"] >= 12 and "result" not in s:
        s["result"] = 2


def _bullets_view(s: State) -> View:
    grid = [[SEAT[p]] + ["🟡" if i < s["ammo"][p] else "" for i in range(3)] for p in (0, 1)]
    rows = [[("➕ Заряд", "load"), ("💥 Огонь", "shoot"), ("🛡 Щит", "guard")]]
    resting = " ".join(SEAT[p] for p in (0, 1) if s["shields"][p])
    lines = ["Патроны"]
    if resting and "result" not in s:
        lines.append(f"Щит отдыхает у {resting}")
    return round_view(s, 12, rows, "Сделайте выбор одновременно.", grid=grid, lines=lines)


BULLETS = Game(
    "bullets",
    "Три патрона",
    "💥",
    "duel",
    "Зарядиться, выстрелить или поднять щит?",
    "Выберите действие тайно. Заряд даёт патрон, максимум три. Выстрел тратит один и побеждает "
    "соперника на зарядке. Два выстрела гасят друг друга. Щит спасает, но дважды подряд его "
    "поднять нельзя. Если за 12 раундов никто не попал, ничья.",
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
            raise Invalid("Недостаточно монет. Попробуйте меньшую ставку.")
    if (offers := submit(s, p, bid)) is None:
        return
    lot = s["rounds"] - 1
    lead = winner(*offers)
    s["awards"].append(lead)
    awarded = "лот снят"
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
    bids = [(str(n), str(n)) for n in _BIDS if n <= max(s["cash"])]
    rows = [bids[i : i + 4] for i in range(0, len(bids), 4)] + [[("Все мои монеты", "all")]]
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
        message = "Сделайте тайную ставку."
    grid[0].extend([""] * (len(s["lots"]) - len(grid[0])))
    view = round_view(s, len(s["lots"]), rows, message, lines=lines, grid=grid)
    if "result" not in s:
        view.status = f"{lot}  ·  {cash}\n{view.status}"
    return view


AUCTION = Game(
    "auction",
    "Тайный аукцион",
    "🏺",
    "duel",
    "Семь лотов и по сто монет. Кто соберёт лучшую коллекцию?",
    "Поставьте игровые монеты тайно. Большая ставка забирает лот и оплачивается. Проигравший "
    "ничего не тратит. При равных ставках лот снимается. Ставка 0 пропускает торги. После семи "
    "лотов или исчерпания обоих кошельков выигрывает тот, у кого больше очков. Если поровну, "
    "сравните остаток монет.",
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
        raise Invalid("Не хватает сил. Можно выбрать 0.")
    if (moves := submit(s, p, strength)) is None:
        return
    for i in (0, 1):
        s["energy"][i] -= moves[i]
    stronger = winner(*moves)
    s["position"] += (-1, 1, 0)[stronger]
    direction = ("← к ①", "к ② →", "ровно")[stronger]
    s["last"] = f"Усилие ① {moves[0]}  ·  ② {moves[1]}  ·  {direction}"
    if abs(s["position"]) == 3 or s["rounds"] == 7 or not any(s["energy"]):
        s["result"] = winner(-s["position"], s["position"])


def _tug_view(s: State) -> View:
    rope = [
        ("🟩" if x < 0 else "🟦" if x > 0 else "") + ("🚩" if x == s["position"] else "━")
        for x in range(-3, 4)
    ]
    energy = f"Силы  ① {s['energy'][0]}  ·  ② {s['energy'][1]}"
    rows = [[(str(n), str(n)) for n in range(min(5, max(s["energy"])) + 1)]]
    view = round_view(
        s, 7, rows, "Потратьте силы от 0 до 5.", grid=[rope], lines=[energy, "① слева   ·   ② справа"]
    )
    view.status = f"{energy}\n{view.status}"
    return view


TUG = Game(
    "tug",
    "Перетягивание",
    "🚩",
    "duel",
    "Сберегите силы для последнего рывка.",
    "У каждого 15 сил на 7 раундов. Тайно выберите усилие от 0 до 5. Оба тратят силы. "
    "Флажок смещается на клетку к тому, кто потратил больше. Игрок ① тянет влево, ② вправо. "
    "Доведите флаг до своего края или удержите на своей половине к концу игры. Если оба "
    "исчерпали силы раньше, подводим итог сразу. Флаг в центре означает ничью.",
    _tug_new,
    _tug_view,
    _tug_play,
)
