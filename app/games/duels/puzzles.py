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
    if action == "?code":
        return f"🔐 Твой код {s['codes'][p]}\n\nЕго угадывает соперник. А ты угадываешь его код."
    if action != "?notes":
        reject()
    log = [f"🔒 Твой код {s['codes'][p]}"]
    if not s["guesses"][p]:
        return (
            log[0] + "\nСоперник угадывает его, а ты угадываешь код соперника.\nТвоих попыток пока нет."
        )
    log.extend(["Твои попытки", "🟩 На месте / 🟦 В другой позиции"])
    for guess in s["guesses"][p]:
        exact, misplaced = _feedback(s["codes"][1 - p], guess)
        log.append(f"{guess}   →   {exact} / {misplaced}")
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
        raise Invalid("Эта цифра уже есть. Нажми другую или сотри последнюю.")
    proposal = s["draft"] + action
    if _exhausted(s, proposal):
        if len(proposal) == 3:
            raise Invalid("Ты уже проверял этот вариант. Выбери другую третью цифру.")
        raise Invalid("Все коды с таким началом уже проверены. Выбери другую вторую цифру.")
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


def describe_attempt(exact: int, moved: int) -> str:
    """Explain the counts without identifying any particular digit."""
    if exact == 3:
        return "Код угадан!"
    if exact + moved == 0:
        return "Ни одной из этих цифр в коде нет."
    if exact == 0:
        return (
            "",
            "Одна цифра есть, но стоит не там.",
            "Две цифры есть, обе не на месте.",
            "Все три цифры есть, но стоят не там.",
        )[moved]
    if moved == 0:
        return (
            "Одна цифра на месте. Других двух в коде нет."
            if exact == 1
            else "Две цифры на месте. Третьей в коде нет."
        )
    if exact == 2:
        return "Две цифры на месте."
    return (
        "Одна на месте, ещё одна не там." if moved == 1 else "Одна на месте, две нужно поменять местами."
    )


def _cipher_view(s: State) -> View:
    done = "result" in s
    p = s["turn"]
    rows = []
    if done:
        if s["result"] == 2:
            end = (
                "Оба угадали за равное число попыток!"
                if s["guesses"][0] and s["guesses"][0][-1] == s["codes"][1]
                else "За 7 попыток никто не угадал код."
            )
        else:
            end = f"Код разгадан! Попытка № {len(s['guesses'][0])}."
        status = f"{end}\n🔓 Коды  ① {s['codes'][0]}  ·  ② {s['codes'][1]}"
    else:
        guess = s["draft"].ljust(3, "□")
        attempt = len(s["guesses"][p]) + 1
        instruction = (
            "Угадай чужой код. Кнопка «Мой код» покажет твой код только тебе.\n"
            "Нажми первую цифру. Нужны 3 разные цифры."
            if not s["guesses"][p]
            else "Нажми первую цифру.",
            "Попытку видят оба. Нажми вторую цифру. Повторять нельзя.",
            "Нажми третью цифру, чтобы сразу проверить код.",
        )[len(s["draft"])]
        status = f"Попытка {attempt} из {_MAX_GUESSES}  ·  {' '.join(guess)}\n{instruction}"
        # In practice the bot replies before the message is updated. Keep the
        # player's own last feedback visible along with the opponent's guess.
        if s["guesses"][1 - p]:
            status += "\nПоследние попытки"
            for player in (p, 1 - p):
                if not s["guesses"][player]:
                    continue
                last = s["guesses"][player][-1]
                exact, moved = _feedback(s["codes"][1 - player], last)
                status += f"\n• {SEAT[player]} {last}  ·  {describe_attempt(exact, moved)}"
            if p == 1 and s["guesses"][0][-1] == s["codes"][1]:
                status += "\nУ ② один шанс на ничью."
        rows = [
            [
                (n, n) if n not in s["draft"] and not _exhausted(s, s["draft"] + n) else ("·", "-")
                for n in _DIGITS
            ],
            [("🔐 Мой код", "?code"), ("📋 Попытки", "?notes")],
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
    return View(status, rows, grid[-6:], ["🟩 На своих местах    🟦 В другом месте"])


CIPHER = Game(
    "cipher",
    "Три цифры",
    "🔐",
    "duel",
    "Подбери код из трёх цифр раньше соперника.",
    "Угадай чужой код за 7 попыток. Жми 3 разные цифры от 1 до 6.\n\n"
    "Код 123, попытка 142\n🟩 1 на месте (цифра 1)\n"
    "🟦 1 не на месте (цифра 2)\n\n"
    "В игре видишь только число совпадений. Оба угадали? Ничья.",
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
        raise Invalid("Эту пару уже забрали. Выбери карточку без галочки.")
    if s["open"] == [cell]:
        raise Invalid("Эта карточка уже открыта. Нажми другую.")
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
        if len(s["open"]) == 1:
            index = s["open"][0]
            status += f"\nКарточка № {index + 1} · {s['deck'][index]}. Нажми другой номер и найди такую же картинку."
        elif s["open"]:
            status += "\nНачни новую попытку. Можно открыть любую карточку, даже одну из этих двух."
        elif s["matched"]:
            status += "\nЗа совпадение ещё один ход. Нажми номер первой карточки."
        else:
            status += (
                "\nНажми любой номер, запомни картинку и открой вторую карточку. "
                "За совпадение забираешь пару и ходишь снова.\nСобери больше пар, чем соперник."
            )
    elif len(s["matched"]) == 16:
        status += "\nВсе 8 пар найдены!"
    else:
        status += "\nПопытки закончились."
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
    "Открой две одинаковые картинки и ходи ещё раз.",
    "Открой две карточки. Совпали? Забери пару и ходи снова. При промахе ход у соперника. "
    "Он может заново открыть любую из этих двух карт. Побеждает тот, кто соберёт больше пар "
    "за 36 попыток на двоих.",
    _pairs_new,
    _pairs_view,
    _pairs_play,
)


_NIM_LIMIT = 3
_NIM_WIDTH = 10
_NIM_LEGACY_WIDTH = 6


def _nim_new() -> State:
    return {
        "piles": RNG.sample(range(7, _NIM_WIDTH + 1), 3),
        "nim_limit": _NIM_LIMIT,
        "turn": 0,
        "last": "",
    }


def _nim_limit(s: State) -> int:
    # Boards saved before the limit existed had up to six sticks per row.
    # A short row on a new board must never switch back to the old rules.
    return s.get("nim_limit", _NIM_LEGACY_WIDTH)


def _nim_moves(s: State) -> dict[str, tuple[int, int]]:
    limit = _nim_limit(s)
    return {
        f"{'abc'[row]}{take}": (row, take)
        for row, n in enumerate(s["piles"])
        for take in range(1, min(n, limit) + 1)
    }


def _nim_example(s: State) -> str:
    """Use the same legal button on both cards. Leave at least one match on the board."""
    largest = max(s["piles"])
    letter = "АБВ"[s["piles"].index(largest)]
    take = min(2, largest, sum(s["piles"]) - 1)
    return (
        "Убери от 1 до 3 спичек из одного ряда. "
        f"Если нажмёшь «{letter} −{take}», в ряду {letter} останется {largest - take}."
    )


def _nim_play(s: State, p: int, action: str) -> None:
    check(s, p)
    moves = _nim_moves(s)
    if not isinstance(action, str) or action not in moves:
        if "nim_limit" in s:
            raise Invalid("Возьми от 1 до 3 спичек из одного ряда. Выбери доступную кнопку.")
        raise Invalid("В этом ряду столько спичек нет. Выбери доступную кнопку.")
    pile, count = moves[action]
    s["piles"][pile] -= count
    s["last"] = f"{SEAT[p]} убрал из ряда {'АБВ'[pile]} · {count}"
    if not any(s["piles"]):
        s["result"] = 1 - p
    else:
        s["turn"] = 1 - p


def _nim_view(s: State) -> View:
    legacy = "nim_limit" not in s
    width = _NIM_LEGACY_WIDTH if legacy else _NIM_WIDTH
    grid = [
        [letter] + ["🔥"] * n + [""] * (width - n) for letter, n in zip("АБВ", s["piles"], strict=True)
    ]
    total = sum(s["piles"])
    lines = [f"Спичек на поле · {total}"]
    if "result" in s:
        lines.append(f"Последнюю взял {SEAT[s['turn']]}")
        return View(f"{SEAT[s['turn']]} взял последнюю спичку и проиграл.", grid=grid, lines=lines)

    rows = [[], [], []]
    for action, (row, count) in _nim_moves(s).items():
        rows[row].append((f"{'АБВ'[row]} −{count}", action))
    rows = [row for row in rows if row]
    counts = "    ·    ".join(f"{letter} {n}" for letter, n in zip("АБВ", s["piles"], strict=True))
    if total == 1:
        instruction = f"Осталась одна спичка. Единственный ход «{rows[0][0][0]}» завершит партию."
    elif legacy:
        instruction = (
            "Эта партия идёт по прежним правилам. Можно убрать любое число спичек из одного ряда."
        )
    else:
        instruction = _nim_example(s)
    status = "\n".join(
        filter(None, (s.get("last"), counts, instruction, "⚠️ Кто берёт последнюю, проигрывает."))
    )
    return View(status, rows, grid, lines)


NIM = Game(
    "nim",
    "Последняя спичка",
    "🔥",
    "duel",
    "Бери от 1 до 3 спичек. Оставь последнюю сопернику.",
    "В каждом ряду от 7 до 10 спичек. За ход убери от 1 до 3 из одного ряда. "
    "Например, «Б −2» уберёт две спички из ряда Б. Кто возьмёт последнюю спичку на всём поле, проиграет.",
    _nim_new,
    _nim_view,
    _nim_play,
)
