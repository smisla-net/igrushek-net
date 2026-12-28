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
    return f"🔒 Твои числа · {chosen}\nПропускают раунд · {blocked}"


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
            raise Invalid("Это число было в твоей прошлой тройке. Выбери другое.")
        if number in picks:
            raise Invalid("Уже выбрано. Нажми «Мои числа», чтобы увидеть свою тройку.")
        picks.append(number)
        return
    if len(picks) != 3:
        raise Invalid("Сначала выбери три разных числа.")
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
        s["last"] = f"Наименьшее без пары · {s['low']}. Игрок {SEAT[lead]} получает +{prize}."
    s["rounds"] += 1
    s["turn"] = s["rounds"] % 2
    if s["rounds"] == len(_PRIZES):
        s["result"] = winner(*s["scores"])


def _unique_view(s: State) -> View:
    done = "result" in s
    n, p = s["rounds"], s["turn"]
    lines = [f"Очки  {scores(s)}"]
    if n:
        lines.append("Последние тройки" if done else "Слева числа прошлого раунда")
    grid = []
    for i in (0, 1):
        old = [("🟨" if v == s["low"] else "⬜") + str(v) for v in s["blocked"][i]]
        marks = ["🟩?" if i == 0 else "🟦?"] * len(s["picks"][i])
        cells = [SEAT[i], *old]
        if not done:
            if old:
                cells.append("│")
            cells.extend(marks + [""] * (3 - len(marks)))
        grid.append(cells)
    if done:
        return View(f"{s['last']}\nИтог  {scores(s)}", [], grid, lines)
    count = len(s["picks"][p])
    lines.insert(0, f"Раунд {n + 1} из 5   ·   Приз +{_PRIZES[n]}")
    if n:
        lines.append("Справа новый выбор")
    rows = []
    if count < 3:
        numbers = [("·", "-") if i in s["blocked"][p] else (str(i), str(i)) for i in range(1, 10)]
        rows = [numbers[j : j + 3] for j in range(0, 9, 3)]
    else:
        rows.append([("🔒 Подтвердить тройку", "ok")])
    rows.append([("Мои числа", "?mine")])
    if count:
        rows[-1].append(("Стереть", "undo"))
    if count == 3:
        instruction = "Проверь «Мои числа» и подтверди тройку. «Стереть» убирает последнюю цифру."
    elif not count and not n:
        instruction = (
            "Тайно выбери 3 разных числа. Общие числа вычеркнем. "
            "Приз получит тот, у кого останется самое маленькое число.\nНабери больше очков за 5 раундов."
        )
    elif not count:
        instruction = (
            "Выбери тайно 3 числа. Твоя прошлая тройка сейчас недоступна. "
            "Побеждает наименьшее число без пары."
        )
    else:
        instruction = "Выбери ещё два числа." if count == 1 else "Выбери последнее число."
        instruction += " Кнопка «Мои числа» покажет выбор только тебе."
    last = f"Итог раунда {n} · {s['last']}" if n else ""
    status = "\n".join(filter(None, (lines[0], last, instruction)))
    return View(status, rows, grid, lines)


UNIQUE = Game(
    "unique",
    "Число без пары",
    "🔣",
    "duel",
    "Выберите по 3 числа. Победит наименьшее без пары.",
    "Тайно выбери и подтверди три разных числа от 1 до 9. Совпадения вычёркиваем. Например, "
    "у ① набор 123, у ② набор 134. Общие 1 и 3 выбывают. Выигрывает ① с двойкой.\n\n"
    "Если тройки одинаковые, приз сгорает. Свои числа нельзя брать в следующем раунде. "
    "Призы за 5 раундов · 1, 2, 1, 2 и 3 очка. Побеждает наибольшая сумма.",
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
            raise Invalid("Сначала нажми «Надуть», чтобы набрать очки.")
        event = "шар завязан"
    elif action in ("pump", "patch"):
        if size >= 8:
            reject()
        protected = action == "patch"
        if protected:
            if not s["saved"][p] or size < 2:
                raise Invalid("Клапан можно использовать с третьего шага один раз за игру.")
            s["saved"][p] = False
        if size + 1 < s["pop"]:
            s["size"] += 1
            return
        if protected:
            event = "шар лопнул, клапан сохранил очки"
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
        row = [SEAT[i], *history, *([""] * (3 - len(history)))]
        if "result" not in s:
            row.append("🛡" if s["saved"][i] else "×")
        grid.append(row)
    if "result" in s:
        lines.append("Три шара у каждого")
        return View(f"{s['last']}\nИтог  {scores(s)}", [], grid, lines)
    p, size = s["turn"], s["size"]
    risk = 0 if size < 2 else round(100 / (9 - size))
    now, future = balloon_value(size), balloon_value(size + 1)
    lines.insert(0, f"Шар {len(s['history'][p]) + 1} из 3")
    lines.append(f"На кону {now}   ·   Риск {risk}%" if size < 8 else "Максимум · 36 очков")
    lines.append("🛡 Клапан есть   ·   × Уже потрачен")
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
    if size == 8:
        note = "Шар больше не вырастет. Нажми «Забрать 36»."
    elif size == 0:
        note = "Нажми «Надуть до 1». Первые два шага безопасны."
        if not s["history"][p]:
            note += "\nЗабери очки до хлопка. Лопнувший шар даст 0. Набери больше очков за три шара."
    elif size == 1:
        note = "Забери 1 очко или нажми «Надуть до 3». Шар точно не лопнет."
    else:
        note = f"Забери {now} или надуй до {future}. Риск хлопка · {risk}%."
        if s["saved"][p]:
            note += f"\n🛡 Клапан сохранит {now} при хлопке. Один раз за игру, только на этот шаг."
    status = "\n".join(filter(None, (lines[0], s["last"], note)))
    return View(status, rows, grid, lines)


BALLOON = Game(
    "balloon",
    "Не лопни шар",
    "🎈",
    "duel",
    "Надуй шар и забери очки, пока он не лопнул.",
    "Надувай шар, чтобы набрать очки. Первые два шага безопасны, потом шар может лопнуть. "
    "«Забрать» сохраняет очки и передаёт ход. Лопнул? За этот шар получишь 0. Предел · 36 очков.\n"
    "🛡 Раз за игру надуй с клапаном. Если шар лопнет на этом шаге, очки сохранятся. "
    "Выиграй по сумме очков за три шара.",
    _balloon_new,
    _balloon_view,
    _balloon_play,
)
