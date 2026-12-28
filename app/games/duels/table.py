"""Small table games. Hands stay behind read-only, seat-specific actions."""

from secrets import SystemRandom

from app.model import Game, Invalid, State, View

from .common import SEAT, check, numbered, reject, scores, winner

RNG = SystemRandom()


def _roll_dice(s: State) -> None:
    s.update(
        dice=[sorted(RNG.choices(range(1, 7), k=5)) for _ in (0, 1)],
        offer=None,
        count=None,
        turn=sum(s["scores"]) % 2,
    )


def _bluff_new() -> State:
    s = {"scores": [0, 0], "last": ""}
    _roll_dice(s)
    return s


def _bluff_private(s: State, p: int, action: str) -> str:
    check(s, p, on_turn=False)
    if action != "?dice":
        reject()
    return "🎲 Твои кубики\n" + "   ".join(str(v) for v in s["dice"][p])


def _min_count(s: State) -> int:
    if not s["offer"]:
        return 1
    n, face = s["offer"]
    return n + (face == 6)


def _min_face(s: State) -> int:
    if s["offer"] and s["offer"][0] == s["count"]:
        return s["offer"][1] + 1
    return 1


def _bluff_play(s: State, p: int, action: str) -> None:
    check(s, p)
    if action == "call":
        if not s["offer"]:
            reject()
        n, face = s["offer"]
        first, second = s["dice"]
        actual = first.count(face) + second.count(face)
        lead = p if actual < n else 1 - p
        s["scores"][lead] += 1
        s["last"] = (
            f"Грань {face}. Нужно хотя бы {n}, выпало {actual}. Очко у {SEAT[lead]}.\n"
            f"① {' '.join(map(str, first))}  ·  ② {' '.join(map(str, second))}"
        )
        if s["scores"][lead] == 2:
            s["result"] = lead
        else:
            _roll_dice(s)
        return
    if s["count"] is None:
        if not action.startswith("n"):
            reject()
        s["count"] = numbered(action[1:], range(_min_count(s), 11))
        return
    if action == "back":
        s["count"] = None
        return
    if not action.startswith("d"):
        reject()
    face = numbered(action[1:], range(_min_face(s), 7))
    s["offer"] = [s["count"], face]
    s["count"] = None
    s["last"] = ""
    s["turn"] = 1 - p


def _bluff_view(s: State) -> View:
    grid = [[SEAT[i]] + ["?"] * 5 for i in (0, 1)]
    if "result" in s:
        grid = [[SEAT[i]] + [str(v) for v in s["dice"][i]] for i in (0, 1)]
        return View(s["last"] + f"\nИтог  {scores(s)}", [], grid, [f"Очки  {scores(s)}"])
    rows = []
    prev = ""
    if s["offer"]:
        n, face = s["offer"]
        prev = f"{SEAT[1 - s['turn']]} заявляет {n} × {face}. Среди всех 10 кубиков хотя бы {n} с числом {face}."
    if s["count"] is None:
        count = [(str(i), f"n{i}") for i in range(_min_count(s), 11)]
        rows.extend(count[i : i + 5] for i in range(0, len(count), 5))
        if not count:
            question = "Выше уже нельзя. Нажми «Не верю!» для проверки. Есть все 10 шестёрок? Очко сопернику. Иначе тебе."
        elif prev:
            question = (
                "Нажми количество для новой заявки или «Не верю!» для проверки. "
                "Если таких кубиков меньше, очко твоё. Иначе оно у соперника."
            )
        elif s["last"]:
            question = "Посмотри «Мои кубики». Для новой заявки нажми количество, потом число на грани."
        else:
            question = (
                "Нажми «Мои кубики». Твои 5 кубиков видны только тебе.\n"
                "Нажми количество, затем число на грани. Например, 3 и 6 означают, "
                "что среди всех 10 кубиков есть хотя бы 3 шестёрки.\nМожно блефовать. Цель · 2 очка."
            )
    else:
        rows.append([(str(i), f"d{i}") for i in range(_min_face(s), 7)])
        rows.append([("Изменить количество", "back")])
        question = f"Количество · {s['count']}. Теперь нажми число на грани."
        if not s["last"]:
            question += f" Если нажмёшь 6, заявишь, что шестёрок хотя бы {s['count']}."
    rows.append([("Мои кубики", "?dice")])
    if prev:
        rows[-1].append(("Не верю!", "call"))
    lines = [f"Очки  {scores(s)}"]
    if prev:
        lines.append(f"Заявка  ·  {n} × {face}")
    if s["count"] is not None:
        # The public caption already shows the count. Keep the previous bid
        # visible while the current player picks a face or changes the count.
        lines.append(f"Заявка  ·  {s['count']} × ?")
    last = f"Прошлый бросок · {s['last']}\n🎲 Кубики брошены заново." if s["last"] else ""
    return View("\n".join(filter(None, (last, prev, question))), rows, grid, lines)


BLUFF = Game(
    "bluff",
    "Верю, не верю",
    "🎲",
    "duel",
    "У каждого 5 кубиков. Соперник блефует или нет?",
    "У каждого 5 тайных кубиков. Заявка 3 × 6 означает, что среди всех десяти есть хотя бы "
    "три шестёрки. Можно блефовать.\n\nПовысь количество или оставь его и выбери грань больше. "
    "Не веришь? Нажми «Не верю!». Если таких кубиков меньше, очко твоё, иначе оно у соперника. "
    "После проверки бросаем заново. Цель 2 очка.",
    _bluff_new,
    _bluff_view,
    _bluff_play,
    _bluff_private,
)


_DECK = tuple(f"{rank}{suit}" for suit in "♠♥♣♦" for rank in (*range(2, 11), "В", "Д", "К", "Т"))


def _value(cards: list[str]) -> int:
    """Every ace counts as 1. Only one can be promoted without exceeding 21."""
    ranks = [card[:-1] for card in cards]
    base = sum(1 if r == "Т" else 10 if r in ("В", "Д", "К") else int(r) for r in ranks)
    return base + 10 if "Т" in ranks and base <= 11 else base


def _deal(s: State) -> None:
    deck = list(_DECK)
    RNG.shuffle(deck)
    hands = [[deck.pop(), deck.pop()] for _ in (0, 1)]
    s.update(deck=deck, hands=hands, turn=s["rounds"] % 2, stood=[False, False])


def _advance(s: State) -> None:
    # Both initial hands can have 21. Always resolve those without asking anyone to draw.
    while True:
        a, b = totals = [_value(hand) for hand in s["hands"]]
        p = s["turn"]
        if totals[p] == 21:
            s["stood"][p] = True
        if max(totals) <= 21:
            if not s["stood"][p]:
                return
            if not s["stood"][1 - p]:
                s["turn"] = 1 - p
                continue
        lead = winner(a if a <= 21 else -1, b if b <= 21 else -1)
        s["rounds"] += 1
        result = "ничья"
        if lead != 2:
            s["scores"][lead] += 1
            result = ("перебор, " if max(a, b) > 21 else "") + f"очко у {SEAT[lead]}"
        s["last"] = f"Итог раздачи · ① {a}  ·  ② {b}  ·  {result}"
        if max(s["scores"]) == 2 or s["rounds"] == 5:
            s["result"] = winner(*s["scores"])
            return
        _deal(s)


def _twenty_new() -> State:
    s = {"scores": [0, 0], "rounds": 0, "last": ""}
    _deal(s)
    return s


def _twenty_play(s: State, p: int, action: str) -> None:
    check(s, p)
    if action == "hit":
        if _value(s["hands"][p]) == 21:
            raise Invalid("У тебя уже 21. Нажми «Стоп».")
        s["hands"][p].append(s["deck"].pop())
    elif action == "stand":
        s["stood"][p] = True
    else:
        reject()
    _advance(s)


def _twenty_secret(s: State, p: int, action: str) -> str:
    check(s, p, on_turn=False)
    if action != "?hand":
        reject()
    hand = s["hands"][p]
    value = _value(hand)
    return f"🃏 Твои карты · {value} из 21\n{'   '.join(hand)}"


def _twenty_view(s: State) -> View:
    done = "result" in s
    lines = [f"Очки  {scores(s)}"]
    if done:
        cards = [f"{SEAT[i]} {' '.join(s['hands'][i])}" for i in (0, 1)]
        width = max(map(len, s["hands"]))
        grid = [[SEAT[i], *hand, *([""] * (width - len(hand)))] for i, hand in enumerate(s["hands"])]
        return View("\n".join([s["last"], *cards, f"Итог  {scores(s)}"]), grid=grid, lines=lines)
    rows = [[("Моя рука", "?hand")], [("Ещё карту", "hit"), ("Стоп", "stand")]]
    title = f"Раздача {s['rounds'] + 1} из 5"
    count = [len(hand) for hand in s["hands"]]
    lines.append(f"Карт  ① {count[0]}  ·  ② {count[1]}")
    width = max(count)
    grid = [[SEAT[i]] + ["?" if n < count[i] else "" for n in range(width)] for i in (0, 1)]
    if not s["rounds"] and max(count) == 2 and not any(s["stood"]):
        tip = (
            "Нажми «Моя рука». Только ты увидишь свои карты. Набери больше соперника, но не больше 21.\n"
            "Нажми «Ещё карту» или закрепи сумму кнопкой «Стоп». Выиграй 2 раздачи."
        )
    elif any(s["stood"]):
        tip = "Соперник уже закончил набор. Нажми «Моя рука». Возьми ещё карту или нажми «Стоп» для сравнения."
    else:
        tip = "Нажми «Моя рука», чтобы проверить сумму. Бери по карте или жми «Стоп». Больше 21? Проиграешь раздачу."
    # A draw can leave the turn, tip and buttons unchanged. Show the same
    # public counts as the card backs, even before the new photo arrives.
    counts = lines[-1] if max(count) > 2 else ""
    status = "\n".join(filter(None, (s["last"], title, counts, tip)))
    return View(status, rows, grid, lines)


TWENTY = Game(
    "twenty",
    "Двадцать одно",
    "🃏",
    "duel",
    "Бери карты. Набери больше соперника, но не больше 21.",
    "Набери больше очков, чем соперник, не превышая 21. Открой «Моя рука» и бери по карте. "
    "Хватит? Нажми «Стоп». Если сразу выпало 21, тоже жми «Стоп».\n"
    "Туз даёт 1 или 11, картинки дают 10. Перебор приносит очко сопернику. "
    "Поровну? Без очков. Игра до 2 побед или 5 раздач.",
    _twenty_new,
    _twenty_view,
    _twenty_play,
    _twenty_secret,
)
