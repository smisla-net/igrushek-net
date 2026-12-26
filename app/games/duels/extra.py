"""Secret number selection and a push-your-luck balloon race."""

from secrets import SystemRandom

from app.model import Game, Invalid, State, View

from .common import SEAT, check, numbered, reject, scores, winner

RNG = SystemRandom()
_PRIZES = (1, 2, 1, 2, 3)


def _unique_new() -> State:
    return {
        "turn": 0,
        "scores": [0, 0],
        "picks": [[], []],
        "blocked": [[], []],
        "rounds": 0,
        "last": "",
        "low": 0,
    }


def _unique_secret(s: State, p: int, action: str) -> str:
    check(s, p, on_turn=False)
    if action != "?mine":
        reject()
    chosen = " · ".join(map(str, s["picks"][p])) or "пока нет"
    blocked = " · ".join(map(str, s["blocked"][p])) or "нет"
    return f"Ваши числа — {chosen}\nНа отдыхе — {blocked}"


def _unique_play(s: State, p: int, action: str) -> None:
    check(s, p)
    picks = s["picks"][p]
    if action == "undo":
        if not picks:
            reject()
        picks.pop()
        return
    if action != "ok":
        number = numbered(action, range(1, 10))
        if len(picks) == 3:
            reject()
        if number in s["blocked"][p]:
            raise Invalid("Это число отдыхает до следующего раунда.")
        if number in picks:
            raise Invalid("Уже выбрано. Проверьте свои числа.")
        picks.append(number)
        return
    if len(picks) != 3:
        raise Invalid("Выберите три разных числа.")
    if not s["picks"][1 - p]:
        s["turn"] = 1 - p
        return

    a, b = s["picks"]
    unique = set(a) ^ set(b)
    s["low"] = min(unique, default=0)
    s["blocked"] = [sorted(a), sorted(b)]
    s["picks"] = [[], []]
    s["last"] = "Тройки совпали, без очков."
    if unique:
        lead = 0 if s["low"] in a else 1
        prize = _PRIZES[s["rounds"]]
        s["scores"][lead] += prize
        s["last"] = f"Первое без пары — {s['low']}. Игрок {SEAT[lead]} получает +{prize}."
    s["rounds"] += 1
    s["turn"] = s["rounds"] % 2
    if s["rounds"] == len(_PRIZES):
        s["result"] = winner(*s["scores"])


def _unique_view(s: State) -> View:
    done = "result" in s
    n, p = s["rounds"], s["turn"]
    lines = [f"Очки  {scores(s)}"]
    if n:
        lines.append("Предыдущие тройки" if done else "Эти числа отдыхают")
    grid = []
    for i in (0, 1):
        old = [("🟨" if v == s["low"] else "⬜") + str(v) for v in s["blocked"][i]]
        marks = ["🟩?" if i == 0 else "🟦?"] * len(s["picks"][i])
        grid.append([SEAT[i], *old] + ([] if done else ["│", *marks, *([""] * (3 - len(marks)))]))
    if done:
        return View(s["last"], [], grid, lines)
    count = len(s["picks"][p])
    lines.insert(0, f"Раунд {n + 1} из 5   ·   Приз +{_PRIZES[n]}   ·   Ход {SEAT[p]}")
    if n:
        lines.append("Справа — новый выбор")
    rows = []
    if count < 3:
        numbers = [("·", "-") if i in s["blocked"][p] else (str(i), str(i)) for i in range(1, 10)]
        rows = [numbers[j : j + 3] for j in range(0, 9, 3)]
    else:
        rows.append([("🔒 Подтвердить тройку", "ok")])
    rows.append([("Мои числа", "?mine")])
    if count:
        rows[-1].append(("Стереть", "undo"))
    instruction = "Подтвердите тройку." if count == 3 else f"Выберите три числа тайно · {count}/3."
    status = "\n".join(filter(None, (lines[0], s["last"], instruction)))
    return View(status, rows, grid, lines)


UNIQUE = Game(
    "unique",
    "Один такой",
    "🔢",
    "duel",
    "Вычеркните совпадения и выиграйте самым маленьким числом.",
    "По очереди тайно выберите по три разных числа от 1 до 9 и подтвердите. Кнопка «Мои числа» "
    "показывает выбор только вам. Совпадения вычёркиваются. Приз получает владелец наименьшего "
    "числа без пары. Если тройки совпали, приз сгорает. В следующем раунде свои три числа "
    "повторять нельзя. За пять раундов разыгрывается 1, 2, 1, 2 и 3 очка. Побеждает наибольшая сумма.",
    _unique_new,
    _unique_view,
    _unique_play,
    _unique_secret,
)


def _balloon_new() -> State:
    return {
        "turn": 0,
        "scores": [0, 0],
        "saved": [True, True],
        "size": 0,
        "pop": RNG.randint(3, 9),
        "history": [[], []],
        "last": "",
    }


def balloon_value(size: int) -> int:
    return size * (size + 1) // 2


def _balloon_play(s: State, p: int, action: str) -> None:
    check(s, p)
    size = s["size"]
    points = balloon_value(size)
    if action == "bank":
        if not size:
            raise Invalid("Сначала надуйте шар.")
        event = "шар завязан"
    elif action in ("pump", "patch"):
        if size >= 8:
            reject()
        protected = action == "patch"
        if protected:
            if not s["saved"][p] or size < 2:
                raise Invalid("Запасной клапан доступен с третьего шага один раз за игру.")
            s["saved"][p] = False
        if size + 1 < s["pop"]:
            s["size"] += 1
            return
        if protected:
            event = "спас клапан"
        else:
            event = "шар лопнул"
            points = 0
    else:
        reject()
    s["scores"][p] += points
    s["history"][p].append(points)
    s["last"] = f"{SEAT[p]} {event} · +{points}"
    if len(s["history"][1]) == 3:
        s["result"] = winner(*s["scores"])
    else:
        s.update(turn=1 - p, size=0, pop=RNG.randint(3, 9))


def _balloon_view(s: State) -> View:
    lines = [f"Очки  {scores(s)}"]
    grid = []
    for i, color in enumerate(("🟩", "🟦")):
        history = [color + str(v) if v else "💥" for v in s["history"][i]]
        grid.append([SEAT[i], *history, *([""] * (3 - len(history))), "🛡" if s["saved"][i] else "·"])
    if "result" in s:
        lines.append("Три шара у каждого")
        return View(s["last"], [], grid, lines)
    p, size = s["turn"], s["size"]
    risk = 0 if size < 2 else round(100 / (9 - size))
    now, future = balloon_value(size), balloon_value(size + 1)
    lines.insert(0, f"Шар {len(s['history'][p]) + 1} из 3   ·   Ход {SEAT[p]}")
    lines.append(f"На кону {now}   ·   Риск {risk}%")
    grid.append(
        ["🟨" + str(balloon_value(i)) if i <= size else str(balloon_value(i)) for i in range(1, 9)]
    )
    rows = []
    if size < 8:
        rows.append([(f"🎈 Надуть до {future}", "pump")])
        if s["saved"][p] and size >= 2:
            rows[0].append(("🛡 С клапаном", "patch"))
    if size:
        rows.append([(f"Забрать {now}", "bank")])
    note = "Предел! Завяжите шар." if size == 8 else f"Риск хлопка на следующем шаге — {risk}%."
    status = "\n".join(filter(None, (lines[0], s["last"], note)))
    return View(status, rows, grid, lines)


BALLOON = Game(
    "balloon",
    "Лопни шар",
    "🎈",
    "duel",
    "Надувайте до предела или заберите очки, пока шар цел.",
    "По очереди надувайте свои шары, по три на игрока. Шар лопнет на случайном шаге от 3 до 9. "
    "Каждый шаг увеличивает награду. Заберите её до хлопка, иначе потеряете очки за этот шар. "
    "Один раз за партию можно надуть с клапаном. Он сохранит текущие очки при хлопке только на этом "
    "шаге и сгорит даже при успехе. После восьмого шага заберите приз. Выигрывает большая сумма.",
    _balloon_new,
    _balloon_view,
    _balloon_play,
)
