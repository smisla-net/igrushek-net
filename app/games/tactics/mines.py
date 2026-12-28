"""Shared markers by default. Optional private predictions never affect public cells."""

from app.model import Game, Invalid, State, View

from .field import RNG, SEAT, active, address, choose, grid, nearby, private, require_seat, winner

SIZE = 6
COUNT = 6
ALL = set(range(SIZE * SIZE))
NEIGHBORS = [nearby(i, SIZE) for i in range(SIZE * SIZE)]
BLANK = "\u2800"  # Telegram needs a nonempty label even on revealed zeroes.
PRIVATE_RULES = (
    "🔎 Нажимай «·». Первый ход безопасен. За чистый ход +1, даже если открылось много клеток. "
    "Мина даёт −2. Число учитывает соседние мины, включая диагонали и взрывы.\n"
    "🔒 После первого открытия можно ставить один личный флажок за ход. "
    "Нажми «Прогноз» и точку. У каждого до 6 прогнозов без замены. Оба могут открыть любую точку.\n"
    "🏆 Когда открыты все мины или все чистые клетки, за верный прогноз +1, за ошибку −1. "
    "Побеждает лидер по очкам."
)


def new() -> State:
    return {
        "turn": 0,
        "open": [],
        "mines": [],
        "scores": [0, 0],
        "log": "Первый ход безопасен.",
        "flags": [],
        "flag_mode": False,
    }


def _reveal(pos: int, mines: set[int], opened: set[int], flags: set[int]) -> None:
    """Flood blank components and their numeric border, preserving marked cells."""
    queue = [pos]
    while queue:
        cell = queue.pop()
        if cell in opened or cell in flags:
            continue
        opened.add(cell)
        if cell not in mines and NEIGHBORS[cell].isdisjoint(mines):
            queue.extend(NEIGHBORS[cell] - opened)


def flag_limit(opened: int) -> int:
    # One cell must remain playable, even when every flag is a bad guess.
    return min(COUNT, len(ALL) - opened - 1)


def is_private(s: State) -> bool:
    return "private_flags" in s or "flag_bonus" in s


def _can_switch(s: State) -> bool:
    return bool(
        s.get("allow_private")
        and not s.get("_practice")
        and not (s["open"] or s.get("flags") or s.get("flag_mode") or is_private(s))
    )


def _can_predict(s: State) -> bool:
    # Never make a public button depend on which squares one player marked.
    return bool(s["open"]) and not s.get("flag_used") and len(s["private_flags"][s["turn"]]) < COUNT


def _predict(s: State, player: int, pos: int) -> None:
    if not _can_predict(s):
        raise Invalid("Можно сделать один прогноз за ход, до шести за партию.")
    guesses = s["private_flags"][player]
    if pos in guesses:
        raise Invalid("У тебя уже есть прогноз на эту клетку. Выбери другую или нажми «Отмена».")
    guesses.append(pos)
    s.update(flag_mode=False, flag_used=True)


def _finish(s: State, mines: set[int]) -> None:
    if is_private(s):
        # No running score change or cell-by-cell reveal, even at the end.
        bonus = [sum(1 if pos in mines else -1 for pos in guesses) for guesses in s.pop("private_flags")]
        s["flag_bonus"] = bonus
        for seat, score in enumerate(bonus):
            s["scores"][seat] += score
        s["log"] += f"\n🔒 За прогнозы · ① {bonus[0]:+d}   ② {bonus[1]:+d}."
    s["result"] = winner(s["scores"])


def play(s: State, player: int, action: str) -> None:
    active(s, player)
    opened = set(s["open"])
    flags = list(s.get("flags", ()))
    marking = s.get("flag_mode", False)
    if action == "private":
        if not _can_switch(s):
            raise Invalid("Личные флажки доступны только до первого хода в партии с другом.")
        s["private_flags"] = [[], []]
        return
    if action == "flag" and not marking:
        if is_private(s) and not _can_predict(s):
            raise Invalid("Сейчас нельзя сделать прогноз. Открой точку.")
        s["flag_mode"] = True
        return
    if action == "cancel" and marking:
        s["flag_mode"] = False
        return
    pos = choose(action, ALL - opened)
    if marking:
        if is_private(s):
            _predict(s, player, pos)
            return
        if pos in flags:
            flags.remove(pos)
        elif len(flags) < flag_limit(len(opened)):
            flags.append(pos)
        else:
            raise Invalid("Сначала сними один из флажков.")
        s.update(flags=flags, flag_mode=False)
        return
    if pos in flags:
        raise Invalid("Здесь флажок. Нажми «🚩 Флажок», затем эту клетку, чтобы снять его.")
    if not opened:
        s["mines"] = RNG.sample(sorted(ALL - {pos}), COUNT)
    mines = set(s["mines"])
    before = len(opened)
    _reveal(pos, mines, opened, set(flags))
    s["open"] = sorted(opened)
    s.pop("flag_used", None)
    boom = pos in mines
    s["scores"][player] += -2 if boom else 1
    result = "мина, −2" if boom else "чисто, +1 за ход"
    if len(opened) - before > 1:
        result = f"открыто клеток · {len(opened) - before}. За весь ход +1"
    s["log"] = f"{SEAT[player]} {address(pos, SIZE)} · {result}."
    if not (ALL - mines - opened) or not (mines - opened):
        _finish(s, mines)
    else:
        if len(flags) > flag_limit(len(opened)):
            # Opening the last unmarked square can leave only flags. Release
            # the oldest one by insertion order, without testing what is under it.
            released = flags.pop(0)
            s["flags"] = flags
            s["log"] += f" Снят старейший флажок в {address(released, SIZE)}, чтобы остался ход."
        s["turn"] = 1 - player


def _prediction_controls(s: State, rows: list) -> str:
    if s["flag_mode"]:
        rows.append([("↩ Отмена", "cancel"), ("🔒 Мои флажки", "?flags")])
        return (
            "🔒 Нажми точку с предполагаемой миной. Прогноз виден только тебе. "
            "После выбора его нельзя изменить.\n↩ «Отмена» вернёт к открытию клеток."
        )
    options = [("🔒 Мои флажки", "?flags")]
    if _can_predict(s):
        options.insert(0, ("🚩 Прогноз", "flag"))
    rows.append(options)
    if not s["open"]:
        task = (
            "Открой точку. За чистый ход +1 даже за целую область, за мину −2. Прогнозы со второго хода."
        )
    else:
        task = "Открой точку. Нажми число, чтобы проверить свои догадки."
        if _can_predict(s):
            task += " До открытия можно сделать один прогноз."
    return f"{s['log']}\n🔎 {task}\n🔒 В финале за верный флажок +1, за ошибку −1."


def secret(s: State, player: int, action: str) -> str:
    private(player, action, "?flags")
    if "result" in s or not is_private(s):
        raise Invalid("Личные флажки в этой партии недоступны.")
    forecasts = s["private_flags"][player]
    # Only show results on tiles already opened by either player.
    marks = []
    for pos in forecasts:
        cell = address(pos, SIZE)
        if pos in s["open"]:
            cell += "✓" if pos in s["mines"] else "×"
        marks.append(cell)
    spots = "  ".join(marks) if marks else "Прогнозов пока нет."
    return (
        f"🔒 Твои флажки · {len(forecasts)}/{COUNT}\n{spots}\n"
        "✓ мина, × чисто. Без знака клетка ещё закрыта. В финале +1 за мину, −1 за ошибку."
    )


def view(s: State) -> View:
    opened = set(s["open"])
    mines = set(s["mines"])
    flags = set(s.get("flags", ()))
    marking = s.get("flag_mode", False)
    done = "result" in s
    limit = flag_limit(len(opened))
    full = len(flags) >= limit
    cells = ["🚩" if i in flags else "·" for i in range(SIZE * SIZE)]
    for pos in ALL if done else opened:
        if pos in mines:
            cells[pos] = "💥" if pos in opened else "💣"
        else:
            n = len(mines & NEIGHBORS[pos])
            cells[pos] = str(n) if n else ""
    rows = []
    status = s["log"].replace(" — ", " · ")
    lines = [
        f"Очки   ① {s['scores'][0]}   ② {s['scores'][1]}",
        f"Взорвалось мин   {len(opened & mines)}/{COUNT}"
        if done
        else f"Скрыто мин   {COUNT - len(opened & mines)}",
        f"Открыто безопасных   {len(opened - mines)}/{len(ALL) - COUNT}",
    ]
    if done:
        status += f"\nИтог · ① {s['scores'][0]}   ② {s['scores'][1]}"
    else:
        available = ALL - opened - flags
        if marking and not is_private(s):
            available = flags if full else ALL - opened
        buttons = [(cell or BLANK, f"c{i}" if i in available else "-") for i, cell in enumerate(cells)]
        rows = [buttons[i : i + SIZE] for i in range(0, len(buttons), SIZE)]
        if is_private(s):
            status = _prediction_controls(s, rows)
            lines.insert(0, "🚩 Выбор прогноза" if marking else "🔒 Личные флажки")
        elif marking:
            rows.append([("↩ Отмена", "cancel")])
            lines.insert(0, "🚩 Режим отметок")
            status = (
                "🚩 Лимит отметок. Нажми флажок, чтобы снять его."
                if full
                else "🚩 Нажми на точку, чтобы поставить флажок. Нажми на флажок, чтобы снять."
            )
            status += "\n↩ «Отмена» вернёт к игре. Ход сохранится."
        else:
            rows.append([("🚩 Флажок", "flag")])
            if _can_switch(s):
                rows[-1].append(("🔒 Личные флажки", "private"))
            lines.append(f"🚩 Флажки   {len(flags)}/{limit}")
            if opened:
                status += "\n🔎 Открывай точки. Пустые клетки уже открыты. Нажми число для подсказки."
            else:
                status += "\n🔎 Открой точку «·». За чистый ход +1 даже за целую область. За мину −2."
            status += (
                "\n🚩 Чтобы снять отметку, нажми «Флажок», затем 🚩."
                if full
                else "\n🚩 Отметь возможную мину без потери хода."
            )
            if _can_switch(s):
                status += "\n🔒 До первого хода можно включить личные флажки. В финале +1 за мину, −1 за ошибку."
    return View(status, rows, grid(cells, SIZE), lines, coords="ru")


def explain(s: State, pos: int, player: int | None = None) -> str:
    """Base deductions on public cells. An authenticated seat can test their own hypotheses."""
    if pos not in ALL or "result" in s:
        raise Invalid("Поле обновилось. Выбери клетку ещё раз.")
    if player is not None:
        require_seat(player)
    visible = [cell for row in view(s).grid for cell in row]
    name = address(pos, SIZE)
    cell = visible[pos]
    if cell == "🚩":
        return f"🚩 {name} · Возможная мина.\n\nВ свой ход нажми «Флажок», затем эту клетку, чтобы снять отметку."
    if cell == "·":
        if s.get("flag_mode") and not is_private(s) and len(s["flags"]) >= flag_limit(len(s["open"])):
            return "🚩 Все флажки заняты. Сними один, нажав на него."
        return f"{name} · Клетка ещё закрыта."
    if cell == "💥":
        return f"💥 {name} · Мина уже взорвалась. Соседние числа всё ещё учитывают её."
    if not cell:
        return f"{name} · Клетка уже открыта. Вокруг неё нет мин, даже по диагонали."
    neighbors = sorted(NEIGHBORS[pos])
    covered = [i for i in neighbors if visible[i] in ("·", "🚩")]
    hidden = [address(i, SIZE) for i in covered]
    marks = s.get("flags", ())
    if is_private(s) and player is not None:
        marks = s["private_flags"][player]
    marked = [address(i, SIZE) for i in covered if i in marks]
    exploded = sum(visible[i] == "💥" for i in neighbors)
    lines = [f"{name} · Мин вокруг {cell}, включая диагонали."]
    if exploded:
        lines.append(f"💥 Уже взорвалось {exploded}.")
    if hidden:
        lines.append("Закрыто · " + ", ".join(hidden))
        left = int(cell) - exploded
        if marked and (player is not None or 0 < left < len(hidden)):
            lines.append("🚩 " + ", ".join(marked))
        if not left:
            lines.append("Их можно открыть без риска.")
        elif left == len(hidden):
            lines.append("В каждой из этих клеток мина." if left > 1 else "В этой клетке мина.")
        elif len(marked) > left:
            lines.append(f"Среди них мин · {left}. Есть лишние флажки.")
        elif marked:
            remaining = left - len(marked)
            effect = f"на остальных мин · {remaining}" if remaining else "остальные безопасны"
            lines.append(f"Среди них мин · {left}. Если 🚩 верны, {effect}.")
        else:
            lines.append(f"Среди них мин · {left}")
    else:
        lines.append("Все соседние клетки открыты.")
    return "\n\n".join(lines)


GAME = Game(
    "mines",
    "Сапёр на двоих",
    "💣",
    "board",
    "Открывай клетки за очки. Число покажет, сколько мин рядом.",
    "🔎 Нажимай «·». Первый ход безопасен. За чистый ход +1 даже за целую область, за мину −2.\n"
    "💣 Цифра учитывает мины вокруг, включая диагонали и взорванные. Пусто, если рядом нет мин.\n"
    "🚩 Нажми «Флажок», затем «·» или 🚩, чтобы поставить или снять общую отметку без потери хода. "
    "До 6 флажков. Одна точка нужна для хода. "
    "Если точек нет, снимается старейший флаг.\n"
    "🏆 Когда открыты все 6 мин или все чистые клетки, побеждает лидер по очкам.",
    new,
    view,
    play,
    secret,
)
