"""Private instructions for one authenticated seat. Never render on the shared board."""

from app.model import Game, Invalid, State, View

from . import capture, courier, dig, ferry, fleet, mines, radio, stars, trail
from .field import address, grid, require_seat


def _fleet(_game, s, seat):
    hits = set(s["shots"][1 - seat])
    ships = s["ships"][seat]
    afloat = sum(not hits.issuperset(ship) for ship in ships)
    lines = [
        " ".join(address(i, fleet.SIZE) + ("×" if i in hits else "") for i in ship) for ship in ships
    ]
    task = (
        "На общем поле твои выстрелы. Нажми точку, чтобы стрелять."
        if s["turn"] == seat
        else "На общем поле выстрелы соперника. После его промаха ход твой."
    )
    legend = "   × попадание" if any("×" in ship for ship in lines) else ""
    last = fleet.last_shot(s)
    report = f"Последний выстрел · {last}\n" if last else ""
    return (
        f"{report}⚓ Твой флот · на плаву {afloat} из {len(ships)}{legend}\n{' / '.join(lines)}\n{task}"
    )


def radar_view(s: State, seat: int) -> View:
    """A single operator's chart. The two layers must never be combined."""
    require_seat(seat)
    if seat == 0:
        cells = ["💣" if pos in s["mines"] else "" for pos in range(radio.SIZE**2)]
    else:
        cells = [radio.direction(pos, dest) for pos, dest in enumerate(s["drift"])]
    cells[radio.PORT] = "⚓"
    cells[s["pos"]] = "🚤"
    course = s["course"]
    if course is not None:
        cells[course] = "🟨" + cells[course]
    lines = [radio.course_report(s, seat)] if course is not None else []
    lines.append(f"Лодка {address(s['pos'], radio.SIZE)}   ·   Порт Е1")
    if seat == 1:
        # The boat covers the current on its own tile. A later move can revisit it.
        dest = address(s["drift"][s["pos"]], radio.SIZE)
        lines.append(f"Течение под лодкой → {dest}")
    lines.append(f"Ходов осталось {s['fuel']}   ·   Якорей {s['power']}")
    return View("", grid=grid(cells, radio.SIZE), lines=lines, coords="ru")


def _radio(game, s, seat):
    course = s["course"]
    if seat == 0:
        chart = "💣 Мины · " + " ".join(address(i, radio.SIZE) for i in sorted(s["mines"]))
        if course is None:
            task = "Выбери стрелкой курс к Е1. Сверь с ②, куда снесёт лодку."
        elif course == radio.PORT:
            task = "Попроси ② подтвердить вход в порт. Там нет течения."
        elif course in s["mines"]:
            task = "Якорь не спасёт от мины на первом шаге."
        else:
            task = "Проверь вторую клетку по своей карте мин."
    else:
        chart = "Течения после шага\n" + "\n".join(radio.landings(s)) if course is None else ""
        if course is None:
            task = "Подскажи ①, куда снесёт лодку после шага."
            if not s["power"]:
                task += " Якорей нет."
        elif course == radio.PORT:
            task = "Нажми «В порт». В Е1 нет сноса."
        elif s["power"]:
            task = (
                "Сверь обе клетки с ①. При мине на первом шаге смени курс. "
                "Если опасен только снос, нажми «Бросить якорь». Иначе «По течению»."
            )
        else:
            task = "Сверь обе клетки с ①. Опасно? Смени курс. Обе чисты? Нажми «По течению»."
    return "\n".join(filter(None, (radio.course_report(s, seat), task, chart)))


def _capture(game, s, seat):
    info = f"Твой цвет {capture.TOKENS[seat]} · клеток {s['board'].count(seat)}"
    if s["turn"] != seat:
        return f"{info}\nПлюсы показывают ходы соперника. Твоя угловая крепость всегда сохраняет цвет."
    options = [int(action[1:]) for row in game.view(s).rows for _, action in row if action != "-"]
    example = max(options, key=lambda cell: len(capture.flips(s["board"], seat, cell)))
    changed = capture.flips(s["board"], seat, example)
    effect = (
        "Перекрасишь " + ", ".join(address(cell, capture.SIZE) for cell in changed) + "."
        if changed
        else "Пока рядом нет фишек, которые можно перекрасить."
    )
    return (
        f"{info}\nВыбери клетку с плюсом. Например, {address(example, capture.SIZE)} "
        f"даст +{1 + len(changed)} к территории.\n{effect}"
    )


def _courier(game, s, seat):
    route = game.secret(s, seat, "?route")
    task = (
        "Выбери стрелку на 1 или 2 клетки."
        if s["pending"][seat] is None
        else "Если вы встретитесь на одной клетке, то обменяетесь адресами до вручения заказа."
    )
    return f"Твоя цель {courier.TARGETS[seat]} · доставлено {s['scores'][seat]}/2\n{route}\n{task}"


def mine_view(s: State, seat: int) -> View:
    """Only the authenticated participant's direct-upload photo may show their guesses."""
    require_seat(seat)
    chart = mines.view(s)
    if mines.is_private(s) and "result" not in s:
        mine = s["private_flags"][seat]
        for pos in mine:
            if pos not in s["open"]:
                y, x = divmod(pos, mines.SIZE)
                chart.grid[y][x] = "🚩"
        chart.lines[0] = f"🔒 Твои флажки   {len(mine)}/{mines.COUNT}"
    return chart


def _mines(game, s, seat):
    if mines.is_private(s):
        info = mines.secret(s, seat, "?flags")
        if s["turn"] != seat:
            task = "Пока ходит соперник, нажимай числа на общем поле для подсказок."
        elif s.get("flag_mode"):
            task = "Отметь мину на общем поле. Прогноз нельзя изменить. Передумал? Жми «Отмена»."
        elif not s["open"]:
            task = "Нажми любую точку. Первый ход безопасен. Даже за область +1 за ход."
        elif s.get("flag_used") or len(s["private_flags"][seat]) >= mines.COUNT:
            task = "Теперь открой точку. Нажми число для подсказки."
        else:
            task = "«Прогноз» и точка ставят флажок только для тебя. Или просто открой точку."
        return f"{info}\n{task}"
    count = len(s.get("flags", ()))
    info = f"💣 Твои очки · {s['scores'][seat]}   🚩 Общих флажков · {count}"
    if s.get("flag_mode"):
        if s["turn"] != seat:
            return (
                info + "\n🚩 Соперник меняет отметки. Флажки видны обоим и не подтверждают наличие мин."
            )
        return info + "\n" + game.view(s).status
    if s["turn"] != seat:
        task = "Ищи безопасный ход по цифрам." if s["open"] else "Первую точку откроет соперник."
        return f"{info}\n🔎 {task}\n🚩 Флажки видны обоим. Под отметкой может быть и чистая клетка."
    task = (
        "Выбери безопасную точку «·». Нажми число для подсказки. Пустые клетки уже открыты."
        if s["open"]
        else "Нажми «·». Первый ход безопасен. За ход +1 даже за целую область."
    )
    flag = (
        "Лимит отметок. Нажми «Флажок», затем 🚩, чтобы снять одну."
        if count >= mines.flag_limit(len(s["open"]))
        else "Нажми «Флажок», затем клетку. Установка и снятие не тратят ход."
    )
    return f"{info}\n🔎 {task}\n🚩 {flag}"


def _trail(game, s, seat):
    owner = s["owner"] == seat
    if s["phase"] == "hide":
        if owner:
            return "🗝 Ты прячешь клад. Нажми на любую точку. Тайник увидишь только ты."
        return (
            "🧭 Ты ищешь клад. Старт в В3. Когда соперник спрячет клад, у тебя будет 5 шагов на поиски."
        )
    diary = game.secret(s, seat, "?clue")
    if owner:
        if s["phase"] == "hint":
            task = "Нажми «Сказать правду»." if s["lied"] else "Выбери «Сказать правду» или «Обмануть»."
        elif len(s["path"]) == trail.BUDGET:
            task = "Искатель делает последний шаг. Больше подсказок не потребуется."
        else:
            task = "После шага искателя дай подсказку, если он ещё не нашёл клад."
    elif s["phase"] == "walk":
        pos = address(s["path"][-1], trail.SIZE)
        left = trail.BUDGET + 1 - len(s["path"])
        task = f"Выбери стрелкой шаг из {pos}. Осталось шагов · {left}."
    else:
        task = "Жди подсказку. 🔥 ближе к кладу, ❄️ дальше."
    return f"📒 {diary}\n{task}"


def _dig(game, s, seat):
    if s["pending"][seat] is not None:
        return game.secret(s, seat, "?pick")
    return f"Цель · 2 из 3. Открыто {len(s['opened'])}. День {s['rounds'] + 1}/{dig.DAYS}.\n{dig.task(s)}"


def _ferry(game, s, seat):
    if s["pending"][seat] is not None:
        return "🎫 " + game.secret(s, seat, "?ticket")
    places = "   ".join(
        f"{name} {space} × {price}"
        for name, space, price in zip(ferry.NAMES, s["space"], ferry.FARES, strict=True)
    )
    return (
        f"🎫 Твои очки · {s['scores'][seat]}\nМеста × очки за пассажира\n{places}\n"
        "Выбери паром и число пассажиров. Если вам двоим не хватит мест, оба получите 0 за рейс."
    )


def _stars(_game, s, seat):
    direction = "↔ слева и справа" if seat == 0 else "↕ сверху и снизу"
    task = (
        "Нажми звезду или точку."
        if s["turn"] == seat
        else "Обсуди с напарником, какие точки нужно зажечь."
    )
    return (
        f"🌌 Зажжено {s['board'].bit_count()}/{stars.N}. Осталось ходов · {stars.LIMIT - s['moves']}.\n"
        f"Твой импульс меняет выбранную клетку и соседей {direction}.\n{task}"
    )


def _fifth(game, s, seat):
    letter = game.secret(s, seat, "?hint")
    if s["pending"][seat] is not None:
        task = "Сравни подсказки с напарником, пока он выбирает."
    elif s["rounds"] == 3:
        task = "В финале вам обоим нужно выбрать верное слово. Проверь все найденные буквы."
    else:
        priority = "Твой голос решающий." if seat == s["rounds"] % 2 else "При споре решает напарник."
        task = f"Назови свою букву напарнику и выбери слово для проверки. {priority}"
    return f"🔎 {letter}\n{task}"


def _fake(game, s, seat):
    if s["claim"] is None:
        if s["turn"] != seat:
            return "🔎 Ты проверяешь вывод. Прочти условие на общем поле. Когда появится заголовок, реши, верить ли ему."
        options = game.secret(s, seat, "?cards")
        task = (
            f"Выбери заголовок. Осталось подделок · {s['lies'][seat]}."
            if s["lies"][seat]
            else "Нажми «Правда». Подделки закончились."
        )
        return f"📰 Ты автор. {task}\n{options}"
    if s["turn"] != seat:
        return "📰 Твой заголовок опубликован. Если соперник ошибётся, очки получишь ты."
    task = "🔎 Проверь вывод на общем поле. Если он верный, нажми «Верю», иначе «Не верю»."
    if s["boost"][seat]:
        task += "\nКнопка ×2 удвоит ставку для обоих один раз за игру."
    return task


_HINTS = {
    "fleet": _fleet,
    "radio": _radio,
    "capture": _capture,
    "courier": _courier,
    "mines": _mines,
    "trail": _trail,
    "dig": _dig,
    "ferry": _ferry,
    "stars": _stars,
    "fifth": _fifth,
    "fake": _fake,
}
KEYS: frozenset[str] = frozenset(_HINTS)


def hint(game: Game, state: State, seat: int) -> str:
    """Return plain text for the recipient only. The caller authenticates the seat."""
    require_seat(seat)
    if "result" in state:
        raise Invalid("Партия завершена.")
    if game.key not in KEYS:
        raise Invalid("Для этой игры нет личной подсказки.")
    return _HINTS[game.key](game, state, seat)
