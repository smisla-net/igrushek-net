"""Turn-based deduction, visual memory and a small impartial game."""

from secrets import SystemRandom

from app.model import Game, Invalid, State, View

from .common import SEAT, check, numbered, reject, scores, winner

RNG = SystemRandom()
_DIGITS = "123456"
_MAX_GUESSES = 7


def _cipher_new() -> State:
    return {
        "codes": ["".join(RNG.sample(_DIGITS, 3)) for _ in range(2)],
        "guesses": [[], []],
        "turn": 0,
        "draft": "",
    }


def _feedback(target: str, guess: str) -> tuple[int, int]:
    exact = sum(a == b for a, b in zip(target, guess, strict=True))
    return exact, len(set(target) & set(guess)) - exact


def _cipher_private(s: State, p: int, action: str) -> str:
    check(s, p, on_turn=False)
    if action != "?notes":
        reject()
    log = [f"Ваш код {s['codes'][p]}", "Ваши ходы · точно / сдвиг"]
    for guess in s["guesses"][p]:
        exact, misplaced = _feedback(s["codes"][1 - p], guess)
        log.append(f"{guess}    {exact} / {misplaced}")
    return "\n".join(log)


def _exhausted(s: State, prefix: str) -> bool:
    # Four possible third digits per two-digit prefix, only seven guesses per seat.
    if len(prefix) < 2:
        return False
    limit = 4 if len(prefix) == 2 else 1
    return sum(g.startswith(prefix) for g in s["guesses"][s["turn"]]) >= limit


def _cipher_play(s: State, p: int, action: str) -> None:
    check(s, p)
    if action == "undo":
        if not s["draft"]:
            reject()
        s["draft"] = s["draft"][:-1]
        return
    if len(action) != 1 or action not in _DIGITS:
        reject()
    if action in s["draft"]:
        raise Invalid("Все три цифры должны быть разными.")
    proposal = s["draft"] + action
    if _exhausted(s, proposal):
        raise Invalid("Все варианты с этим началом уже проверены. Выберите другую цифру.")
    if len(proposal) < 3:
        s["draft"] = proposal
        return

    s["guesses"][p].append(proposal)
    # Cache only hints already shown on the board. Training never receives the answer.
    s.setdefault("observations", [[], []])[p].append([proposal, *_feedback(s["codes"][1 - p], proposal)])
    s["draft"] = ""
    s["turn"] = 1 - p
    if p == 1:
        # Always give the second player the same number of complete attempts.
        solved = [int(s["guesses"][i][-1] == s["codes"][1 - i]) for i in (0, 1)]
        if any(solved) or len(s["guesses"][1]) == _MAX_GUESSES:
            s["result"] = winner(*solved)


def _cipher_view(s: State) -> View:
    done = "result" in s
    p = s["turn"]
    rows = []
    if done:
        status = f"Коды игроков ① {s['codes'][0]}  ·  ② {s['codes'][1]}"
    else:
        guess = s["draft"].ljust(3, "·")
        attempt = len(s["guesses"][p]) + 1
        status = f"Ход {SEAT[p]}  ·  Попытка {attempt} из {_MAX_GUESSES}  ·  {' '.join(guess)}"
        if p == 1 and s["guesses"][0][-1] == s["codes"][1]:
            status += "\n① угадал код. У ② осталась попытка для ничьей."
        rows = [
            [
                (n, n) if n not in s["draft"] and not _exhausted(s, s["draft"] + n) else ("·", "-")
                for n in _DIGITS
            ],
            [("Мой код и ходы", "?notes")],
        ]
        if s["draft"]:
            rows[1].append(("Стереть", "undo"))

    # A row is a public guess, its exact matches and its misplaced matches.
    grid = []
    for i in range(len(s["guesses"][0])):
        for player in (0, 1):
            if i < len(s["guesses"][player]):
                number = s["guesses"][player][i]
                exact, elsewhere = _feedback(s["codes"][1 - player], number)
                grid.append([SEAT[player], *number, "│", f"🟩{exact}", f"🟦{elsewhere}"])
    if not done:
        grid.append([SEAT[p], *s["draft"].ljust(3), "│", "·", "·"])
    status += "\nПосле черты — на месте и на других местах."
    return View(status, rows, grid[-6:], ["🟩 На месте    🟦 На других местах"])


CIPHER = Game(
    "cipher",
    "Три цифры",
    "🔐",
    "duel",
    "Раскройте три цифры соперника раньше, чем он угадает ваши.",
    "Бот выдал каждому три разные цифры от 1 до 6. Подберите код соперника по порядку. "
    "Нажатие третьей цифры сразу проверяет ответ. Два числа после черты показывают, сколько "
    "цифр на своём месте и сколько есть в коде, но стоят не там. У каждого до 7 попыток. "
    "Если первый угадает, второй может сравнять счёт ответным ходом.",
    _cipher_new,
    _cipher_view,
    _cipher_play,
    _cipher_private,
)


_PAIRS = ("🍒", "🦊", "☀️", "💎", "⚽", "🌵", "🌙", "🚗", "🍄", "🍉", "🐳", "🍋", "🎸", "🚀", "🍎")
_PAIR_LIMIT = 36


def _pairs_new() -> State:
    deck = RNG.sample(_PAIRS, 8) * 2
    RNG.shuffle(deck)
    return {"deck": deck, "open": [], "matched": [], "scores": [0, 0], "turns": 0, "turn": 0, "last": ""}


def _pairs_play(s: State, p: int, action: str) -> None:
    check(s, p)
    cell = numbered(action, range(16))
    if cell in s["matched"]:
        raise Invalid("Эту пару уже забрали.")
    if s["open"] == [cell]:
        raise Invalid("Откройте другую карточку.")
    # A training opponent can remember the last eight exposed positions.
    s["seen"] = [record for record in s.get("seen", []) if record[0] != cell][-7:]
    s["seen"].append([cell, s["deck"][cell]])
    if len(s["open"]) != 1:
        # Leave a non-matching pair visible until the next player's first tap.
        s["open"] = [cell]
        s["last"] = ""
        return
    first = s["open"][0]
    s["turns"] += 1
    face = s["deck"][first]
    if face == s["deck"][cell]:
        s["matched"].extend((first, cell))
        s["scores"][p] += 1
        s["open"] = []
        s["last"] = f"{SEAT[p]} забирает пару {face} {face}."
    else:
        s["open"].append(cell)
        s["turn"] = 1 - p
        s["last"] = f"{face} и {s['deck'][cell]} не совпали."
    if len(s["matched"]) == 16 or s["turns"] >= _PAIR_LIMIT:
        s["result"] = winner(*s["scores"])


def _pairs_view(s: State) -> View:
    finished = "result" in s
    status = f"Пары  {scores(s)}  ·  Попытки {s['turns']}/{_PAIR_LIMIT}"
    if s["last"]:
        status += "\n" + s["last"]
    if not finished:
        task = "найдите пару" if len(s["open"]) == 1 else "откройте карточку"
        status += f"\nХод {SEAT[s['turn']]} — {task}."
    keys, grid = [], []
    for index, card in enumerate(s["deck"]):
        if index in s["matched"]:
            keys.append(("✓", "-"))
            grid.append("🟩" + card)
        elif index in s["open"] or finished:
            keys.append((card, "-" if len(s["open"]) == 1 else str(index)))
            grid.append(card)
        else:
            keys.append((str(index + 1), str(index)))
            grid.append(str(index + 1))
    return View(
        status,
        [] if finished else [keys[i : i + 4] for i in range(0, 16, 4)],
        [grid[i : i + 4] for i in range(0, 16, 4)],
        [f"Пары  {scores(s)}"],
    )


PAIRS = Game(
    "pairs",
    "Найди пару",
    "🍒",
    "board",
    "Запоминайте картинки. Восемь пар на шестнадцати карточках.",
    "Откройте две карточки. За совпадение получаете пару и ходите снова. При промахе "
    "ход переходит сопернику. Картинки промаха остаются видны до его первого нажатия. "
    "Можно снова открыть одну из них. Побеждает тот, кто соберёт больше пар за 36 попыток на двоих.",
    _pairs_new,
    _pairs_view,
    _pairs_play,
)


def _nim_new() -> State:
    return {"piles": RNG.sample(range(2, 7), 3), "turn": 0, "last": ""}


def _nim_play(s: State, p: int, action: str) -> None:
    check(s, p)
    if len(action) != 2 or action[0] not in "abc":
        reject()
    pile = "abc".index(action[0])
    count = numbered(action[1], range(1, s["piles"][pile] + 1))
    s["piles"][pile] -= count
    s["last"] = f"{SEAT[p]} взял из ряда {'АБВ'[pile]} · {count} шт."
    if not any(s["piles"]):
        s["result"] = 1 - p
    else:
        s["turn"] = 1 - p


def _nim_view(s: State) -> View:
    rows, grid = [], []
    for row, n in enumerate(s["piles"]):
        letter = "АБВ"[row]
        grid.append([letter] + ["🔥"] * n + [""] * (6 - n))
        if n and "result" not in s:
            rows.append([(f"{letter} −{i}", "abc"[row] + str(i)) for i in range(1, n + 1)])
    if "result" in s:
        status = "Последняя спичка взята."
    else:
        status = f"Ход {SEAT[s['turn']]} · Не берите последнюю спичку!"
    return View(
        status + ("\n" + s["last"] if s["last"] else ""),
        rows,
        grid,
        [f"Осталось спичек  ·  {sum(s['piles'])}"],
    )


NIM = Game(
    "nim",
    "Последняя спичка",
    "🔥",
    "duel",
    "Заставьте соперника взять последнюю спичку.",
    "За ход уберите любое число спичек из одного ряда, минимум одну. Например, «Б −2» убирает "
    "две из ряда Б. Кто забрал последнюю спичку со всего поля, проигрывает.",
    _nim_new,
    _nim_view,
    _nim_play,
)
