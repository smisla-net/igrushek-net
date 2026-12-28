"""Private, read-only reminders for one participant. Never send these to a shared board."""

from collections import Counter

from app.model import Game, Invalid, State

from .common import SEAT, check
from .extra import _PRIZES, balloon_value
from .puzzles import _MAX_GUESSES, _nim_example
from .table import _min_face, _value
from .words import _length


def _cipher(game, s, p):
    notes = game.secret(s, p, "?notes").replace("   →   ", " → ")
    total = len(s["guesses"][p])
    observations = s.get("observations", [[], []])[p]
    if observations and observations[-1][1] == 3:
        return f"{notes}\nКод разгадан! Соперник ещё может сравнять счёт."
    target = f"Угадай код игрока {SEAT[1 - p]}."
    if total == 0:
        notes = notes.splitlines()[0]
        target += " Твой код ищет соперник."
    if s["turn"] == p:
        step = ("первую", "вторую", "третью")[len(s["draft"])]
        if p == 1 and s["guesses"][0] and s["guesses"][0][-1] == s["codes"][p]:
            target = "Твой шанс на ничью. Угадай код ①."
        target += f" Нажми {step} цифру."
    elif total == _MAX_GUESSES:
        target = "Ты использовал все 7 попыток."
    return f"{notes}\n{target}"


def _cards(game, s, p):
    hand = game.secret(s, p, "?hand")
    value = _value(s["hands"][p])
    if s["stood"][p]:
        note = "Твоя сумма уже зафиксирована."
    elif value == 21:
        note = "Максимум! Нажми «Стоп»." if s["turn"] == p else "Максимум! Больше карт не нужно."
    else:
        note = f"До 21 осталось {21 - value}. Выиграно раздач · {s['scores'][p]} из 2."
    return f"{hand}\n{note}"


def _dice(game, s, p):
    hand = game.secret(s, p, "?dice")
    counts = Counter(s["dice"][p])
    if s["turn"] == p and s["count"] is not None:
        start = _min_face(s)
        options = "только 6" if start == 6 else f"от {start} до 6"
        return f"{hand}\nКоличество · {s['count']}. Теперь выбери число на грани ({options})."
    if s["offer"]:
        amount, face = s["offer"]
        need = amount - counts[face]
        fact = f"Заявка {amount} × {face}. У тебя таких кубиков · {counts[face]}."
        if need <= 0:
            proof = "Твоих кубиков уже хватает."
        elif need > 5:
            proof = "Даже пяти кубиков соперника не хватит."
        else:
            proof = f"У соперника нужно ещё хотя бы {need}."
        if s["turn"] == p and [amount, face] == [10, 6]:
            proof += " Это максимум. Нажми «Не верю!»."
        return f"{hand}\n{fact} {proof}"
    face, n = counts.most_common(1)[0]
    if n == 1:
        return hand + "\nУ тебя все грани разные. Для любой пары нужен кубик соперника."
    example = (
        f"У тебя уже есть {n} кубика с числом {face}." if n < 5 else f"На всех твоих кубиках {face}."
    )
    if s["turn"] == p:
        return f"{hand}\n{example} Нажми {n}, затем {face} для верной заявки или рискни и заяви больше."
    return f"{hand}\n{example} Сравни их с заявкой соперника, когда она появится."


def _keys(game, s, p):
    clue = game.secret(s, p, "?key")
    used = len(s["attempts"])
    if used >= 2:
        clue += f"\n💡 Общая подсказка · {s['hints'][2]}"
    return f"{clue}\nСлово из {len(s['word'])} букв. Общих попыток осталось · {4 - used}."


def _wave(game, s, p):
    answer = s["pending"][p]
    if answer is not None:
        return f"🔒 Твоё слово «{answer}».\nОно откроется на поле вместе с ответом напарника."
    left, right = s["pair"]
    if not s["used"]:
        return f"🌊 «{left}» и «{right}»\nПредставь, где они встречаются вместе. Какое слово первым придёт в голову напарнику?"
    history = game.secret(s, p, "?past")
    return f"🌊 Что связывает «{left}» и «{right}»?\n{history}"


def _clues(game, s, p):
    revealed = s["revealed"]
    card = s["cards"][len(s["cleared"])]
    clues = "\n".join(f"• {h}" for h in card[1 : revealed + 1])
    tip = "Проверь длину. Ошибка тратит попытку." if p == s["turn"] else "Предложи напарнику свою версию."
    return f"💡 {_length(card[0])}  ·  общих попыток осталось {4 - revealed}\n{clues}\n{tip}"


def _letters(game, s, p):
    remaining = game.view(s).grid[0].count("")
    chances = s["guesses"][p]
    info = f"🔤 {s['topic']} · Твои очки · {s['scores'][p]}. Скрыто букв · {remaining}."
    if not chances:
        return info + "\nПопытки назвать слово закончились. Ищи повторяющиеся буквы."
    if s.get("_typing") and p == s["turn"]:
        return (
            f"{info}\nВведи {_length(s['word'])}. «Моё слово» покажет черновик. "
            "Вернуться к буквам можно без потери попытки."
        )
    return (
        f"{info}\nПопыток назвать слово · {chances}. Точная разгадка принесёт тебе ещё {remaining + 1}."
    )


def _gestures(game, s, p):
    options = {
        int(action): label for row in game.view(s).rows for label, action in row if action.isdigit()
    }
    mine = s["pending"][p]
    score = f"Твои очки · {s['scores'][p]} из 3."
    if mine is not None:
        return f"🔒 Твой выбор · {options[mine]}\n{score}"
    history = s["history"]
    if history:
        previous = "  ".join(options[moves[1 - p]].split()[0] for moves in history[-3:])
        score += f"\nПоследние знаки соперника · {previous}"
    if game.key == "elements":
        return f"{score}\n{game.secret(s, p, '?beats')}"
    if history:
        return f"{score}\nТвой прошлый жест · {options[history[-1][p]]}."
    return f"{score}\nВыбери жест тайно. Соперник увидит его только после своего выбора."


def _bullets(game, s, p):
    ammo = s["ammo"][p]
    action = s["pending"][p]
    labels = {"load": "➕ Заряд", "shoot": "💥 Огонь", "guard": "🛡 Щит"}
    if action is not None:
        left = ammo + {"load": 1, "shoot": -1, "guard": 0}[action]
        return f"🔒 Твой выбор · {labels[action]}\nПатронов после этого раунда · {left}."
    options = []
    if ammo < 3:
        options.append(labels["load"])
    if ammo:
        options.append(labels["shoot"])
    if not s["shields"][p]:
        options.append(labels["guard"])
    enemy = s["ammo"][1 - p]
    if not enemy:
        tip = "У соперника нет патронов. В этом раунде он не сможет выстрелить."
    elif s["shields"][p]:
        tip = "Щит уже был в прошлом раунде. Два раза подряд его взять нельзя."
    else:
        tip = "Если ждёшь выстрела, щит тебя защитит."
    return f"Твои патроны · {ammo} из 3. У соперника · {enemy}.\nМожно нажать · {'  ·  '.join(options)}.\n{tip}"


def _auction(game, s, p):
    cash = s["cash"][p]
    index = s["rounds"]
    bid = s["pending"][p]
    info = f"🪙 Твои монеты · {cash}. Твои очки · {s['scores'][p]}."
    if bid is not None:
        if bid == 0:
            return f"{info}\nТы пропускаешь этот лот. Монеты останутся у тебя."
        return f"{info}\n🔒 Твоя ставка · {bid}. Если выиграешь лот, останется монет · {cash - bid}."
    if not cash:
        return info + "\nМонет нет. Нажми 0, чтобы пропустить торги."
    remaining = len(s["lots"]) - index - 1
    after = (
        f"После него ещё лотов · {remaining}. Сохрани часть монет для следующих ставок."
        if remaining
        else "Это последний лот. При равном счёте решит остаток монет."
    )
    return f"{info}\nЗа лот «{s['lots'][index]}» получишь +{s['values'][index]}. {after}"


def _tug(game, s, p):
    energy = s["energy"][p]
    distance = 3 + s["position"] * (1 if p == 0 else -1)
    power = s["pending"][p]
    side = ("влево", "вправо")[p]
    info = f"🚩 Ты тянешь {side}. До твоего края клеток · {distance}."
    if power is not None:
        return f"{info}\n🔒 Твоё усилие · {power}. В запасе останется {energy - power}."
    if not energy:
        return f"{info}\nСил не осталось. Нажми 0."
    return f"{info}\nТвой запас сил · {energy}. Можешь потратить до {min(5, energy)}. Силы не вернутся даже при равенстве."


def _pairs(game, s, p):
    total = s["scores"][p]
    info = f"🍒 Твои пары · {total}. Ещё на поле · {8 - sum(s['scores'])}."
    if s["open"]:
        positions = "  ·  ".join(f"№ {i + 1}" for i in s["open"])
        task = "Запомни картинку и номер каждой открытой карточки."
        if p == s["turn"]:
            task = (
                "Найди вторую такую же."
                if len(s["open"]) == 1
                else "Любую из этих карт можно открыть снова."
            )
        return f"{info}\n{positions}\n{task}"
    if p == s["turn"]:
        return f"{info}\nОткрой карточку без галочки. Запомни её номер и картинку."
    return (
        f"{info}\nСледи за номерами, которые открывает соперник. Их можно использовать в своей попытке."
    )


def _nim(game, s, p):
    remaining = sum(s["piles"])
    if remaining == 1:
        return (
            "🔥 Осталась одна спичка. Её придётся взять тебе."
            if s["turn"] == p
            else "🔥 Ты оставил сопернику последнюю спичку."
        )
    piles = "  ·  ".join(f"{letter} {n}" for letter, n in zip("АБВ", s["piles"], strict=True) if n)
    if "nim_limit" not in s:
        task = "В этой партии ещё можно убрать целый ряд за ход."
    elif s["turn"] == p:
        task = _nim_example(s)
    else:
        task = "За ход соперник может убрать до 3 спичек из одного ряда."
    return f"🔥 В рядах осталось · {piles}\n{task}\nОставь последнюю спичку сопернику."


def _unique(game, s, p):
    info = game.secret(s, p, "?mine")
    mine = s["picks"][p]
    if len(mine) == 3:
        action = "Проверь числа и подтверди тройку." if p == s["turn"] else "Твоя тройка уже закрыта."
        return f"{info}\n{action}"
    available = [str(i) for i in range(1, 10) if i not in mine and i not in s["blocked"][p]]
    info += f"\nМожно выбрать · {' '.join(available)}. Награда раунда +{_PRIZES[s['rounds']]}."
    if not mine:
        info += (
            "\nУчти, что свои числа нельзя будет выбрать в следующем раунде."
            if s["rounds"] < 4
            else "\nЭто последний раунд. Беречь числа уже не нужно."
        )
    return info


def _balloon(game, s, p):
    count = len(s["history"][p])
    score = f"🎈 Твои очки · {s['scores'][p]}. Сыграно шаров · {count} из 3."
    if count == 3:
        return score + "\nВсе твои шары сыграны. Твой итог уже не изменится."
    shield = "Твой клапан ещё цел." if s["saved"][p] else "Клапан уже использован."
    if s["turn"] != p:
        return f"{score}\n{shield}"
    size = s["size"]
    if size == 8:
        return f"{score}\nНажми «Забрать 36». Это максимум за шар."
    action = (
        f"Забрать {balloon_value(size)} или надуть до {balloon_value(size + 1)}?"
        if size
        else "Первые два шага безопасны."
    )
    return f"{score}\n{shield} {action}"


_HINTS = {
    "cipher": _cipher,
    "twenty": _cards,
    "bluff": _dice,
    "keys": _keys,
    "wave": _wave,
    "clues": _clues,
    "letters": _letters,
    "rps": _gestures,
    "elements": _gestures,
    "bullets": _bullets,
    "auction": _auction,
    "tug": _tug,
    "pairs": _pairs,
    "nim": _nim,
    "unique": _unique,
    "balloon": _balloon,
}
KEYS: frozenset[str] = frozenset(_HINTS)


def hint(game: Game, state: State, seat: int) -> str:
    """Build only the private body for an active seat. The parent renders names and status."""
    check(state, seat, on_turn=False)
    if game.key not in KEYS:
        raise Invalid("Для этой игры нет личной подсказки.")
    return _HINTS[game.key](game, state, seat)
