"""Association, clue and letter rounds with individually confirmed answers."""

import re
from secrets import SystemRandom
from time import time

from app.model import Game, Invalid, State, View

from .common import (
    SEAT,
    available,
    check,
    numbered,
    reject,
    scores,
    simultaneous,
    submit,
    winner,
)
from .lexicon import CLUES, SEEDS, TOPICS

RNG = SystemRandom()


def _key(word: str) -> str:
    return word.lower().replace("ё", "е")


def _read(action: str) -> str:
    if not action.startswith("text:"):
        reject()
    word = action[5:].strip()
    if not re.fullmatch("[А-Яа-яЁё]{2,20}", word):
        raise Invalid("Введи одно слово без пробелов, от 2 до 20 русских букв.")
    return word.lower()


def _length(word: str) -> str:
    # All accepted answers are between 2 and 20 letters.
    return f"{len(word)} " + ("буквы" if len(word) <= 4 else "букв")


def _wave_new() -> State:
    return dict(simultaneous(), pair=list(RNG.choice(SEEDS)), used=[])


def _wave_play(s: State, p: int, action: str) -> None:
    available(s, p)
    word = _read(action)
    if _key(word) in {_key(w) for w in [*s["used"], *s["pair"]]}:
        raise Invalid("Такое слово уже было на поле. Попробуй новую ассоциацию.")
    if (words := submit(s, p, word)) is None:
        return
    s["used"].extend(s["pair"])
    s["pair"] = words
    if _key(words[0]) == _key(words[1]):
        s["result"] = 3
    elif s["rounds"] == 4:
        s["result"] = 4


def _wave_history(s: State, p: int, action: str) -> str:
    check(s, p, on_turn=False)
    if action != "?past" or not s["used"]:
        reject()
    # Only previously revealed pairs. A submitted answer and a draft are private.
    past = s["used"]
    pairs = [f"{a}  ·  {b}" for a, b in zip(past[::2], past[1::2], strict=True)]
    return "\n".join(["Эти слова уже были. Не повторяй их.", *pairs])


def _wave_view(s: State) -> View:
    left, right = s["pair"]
    step = s["rounds"] + 1
    answers = f"① {left}   ·   ② {right}"
    if "result" in s:
        event = (
            f"Совпали в раунде {s['rounds']} из 4!"
            if s["result"] == 3
            else "Четыре раунда без совпадений."
        )
        return View(f"{event}\n{answers}", lines=[left.upper(), right.upper(), event])
    rows = [[("🌊 Моя ассоциация", "input")]]
    if s["used"]:
        topic = f"Ваши ответы стали новой парой\n{answers}"
        rows.append([("Ранее на поле", "?past")])
    else:
        topic = f"«{left}» и «{right}»"
    question = (
        "💭 Не договаривайтесь. Победа за одинаковые ответы! Какое новое слово связывает эту пару?"
        if not s["used"]
        else "💭 Не повторяйте прежние слова. Какое новое слово связывает эту пару?"
    )
    status = f"🎯 Раунд {step} из 4  ·  {topic}\n{question}"
    if any(word is not None for word in s["pending"]):
        status += "\n🔒 Ответы откроются вместе."
    lines = [left.upper(), right.upper(), f"Попытка {step} из 4"]
    return View(status, rows, lines=lines)


WAVE = Game(
    "wave",
    "На одной волне",
    "🌊",
    "coop",
    "Кино и кукуруза. Оба подумали про попкорн? Вы выиграли!",
    "Каждый тайно ищет общее слово. Кино и кукуруза → попкорн. Откроем ответы вместе. "
    "Совпали? Победа! Иначе это новая пара. 4 раунда, от 2 до 20 букв, Е = Ё. "
    "Слова с поля повторять нельзя.",
    _wave_new,
    _wave_view,
    _wave_play,
    _wave_history,
)


def _clues_new() -> State:
    return {
        "cards": [list(row) for row in RNG.sample(CLUES, 5)],
        "revealed": 1,
        "cleared": [],
        "misses": [],
        "turn": 0,
        "last": "",
    }


def _clues_play(s: State, p: int, action: str) -> None:
    check(s, p)
    guess = _read(action)
    answer = s["cards"][len(s["cleared"])][0]
    if _key(guess) in s["misses"]:
        raise Invalid("Уже пробовали это слово. Набери другое.")
    got_it = _key(guess) == _key(answer)
    s["turn"] = 1 - p
    if not got_it and s["revealed"] < 3:
        s["misses"].append(_key(guess))
        s["revealed"] += 1
        s["last"] = f"«{guess}» не подошло. Открыта подсказка."
        return
    s["last"] = f"{'Угадали' if got_it else 'Не угадали'} слово «{answer}»."
    s["cleared"].append(got_it)
    s["misses"] = []
    s["revealed"] = 1
    if s["cleared"].count(True) == 3:
        s["result"] = 3
    elif s["cleared"].count(False) == 3:
        s["result"] = 4


def _clues_view(s: State) -> View:
    count = len(s["cleared"])
    progress = [("🟩✓" if success else "⬜×") for success in s["cleared"]] + [""] * (5 - count)
    score = f"До победы осталось угадать · {3 - sum(s['cleared'])}"
    if "result" in s:
        score = f"Угадано · {sum(s['cleared'])} из {count}"
        reason = "Три верных ответа!" if s["result"] == 3 else "Три загадки остались без ответа."
        return View(f"{s['last']}\n{score}. {reason}", grid=[progress[:count]], lines=[score])
    hints = s["cards"][count][1 : s["revealed"] + 1]
    length = _length(s["cards"][count][0])
    question = f"Слово {count + 1} из 5  ·  {length}  ·  попыток осталось {4 - s['revealed']}"
    if count == 0 and s["revealed"] == 1:
        question = (
            "Угадайте вместе 3 слова из 5. По очереди называйте по одному существительному. "
            "После ошибки появится подсказка.\n" + question
        )
    status = "\n".join(filter(None, (s["last"], question, *(f"• {h}" for h in hints))))
    return View(
        status,
        [[("💡 Назвать слово", "input")]],
        [progress],
        [score, f"Подсказка {s['revealed']} из 3", hints[-1]],
    )


CLUE_GAME = Game(
    "clues",
    "Три подсказки",
    "💡",
    "word",
    "Отгадайте 3 слова из 5. Ошибка откроет подсказку.",
    "Угадайте 3 слова из 5. Отвечайте по очереди. На слово у вас 3 общие попытки. "
    "Проверь длину перед подтверждением. Неверный ответ тратит попытку и открывает подсказку. "
    "После третьей ошибки увидите ответ. Введите одно существительное в именительном падеже. Е = Ё.",
    _clues_new,
    _clues_view,
    _clues_play,
)


_LETTERS = "абвгдежзийклмнопрстуфхцчшщъыьэюя"


def _letters_new() -> State:
    topic = RNG.choice(list(TOPICS))
    return {
        "topic": topic,
        "word": RNG.choice(TOPICS[topic].split()),
        "tried": "",
        "scores": [0, 0],
        "guesses": [2, 2],
        "turn": 0,
        "last": "",
    }


def _letters_play(s: State, p: int, action: str) -> None:
    check(s, p)
    target = _key(s["word"])
    if action.startswith("text:"):
        if not s["guesses"][p]:
            raise Invalid("Попытки назвать слово закончились. Нажми букву.")
        guess = _read(action)
        if len(guess) != len(target):
            raise Invalid(f"Нужно {_length(target)}. Попытка не потрачена.")
        s["guesses"][p] -= 1
        if _key(guess) == target:
            remaining = sum(letter not in s["tried"] for letter in target)
            s["scores"][p] += remaining + 1
            s["last"] = f"{SEAT[p]} называет слово и получает +{remaining + 1}."
            s["result"] = winner(*s["scores"])
            return
        s["last"] = f"{SEAT[p]} ошибается со словом «{guess}»."
    elif action.startswith("l"):
        letter = _LETTERS[numbered(action[1:], range(len(_LETTERS)))]
        if letter in s["tried"]:
            raise Invalid("Эту букву уже называли. Выбери другую.")
        s["tried"] += letter
        points = target.count(letter)
        s["scores"][p] += points
        s["last"] = f"{SEAT[p]} · {letter.upper()}  ·  " + (f"+{points}" if points else "мимо")
        if all(c in s["tried"] for c in target):
            s["result"] = winner(*s["scores"])
            return
    else:
        reject()
    s["turn"] = 1 - p


def _letters_view(s: State) -> View:
    done = "result" in s
    cells = [letter.upper() if done or _key(letter) in s["tried"] else "·" for letter in s["word"]]
    # Keep the word on a single line, even when it has an odd number of characters.
    grid = [["🟩" + c if c != "·" else "" for c in cells]]
    word = "".join(cells) if done else " ".join(cells).replace("·", "□")
    title = f"{s['topic']}  ·  {word}"
    rows = []
    status = [title, s["last"]]
    if not done:
        p = s["turn"]
        buttons = [
            (letter.upper(), f"l{i}") if letter not in s["tried"] else ("·", "-")
            for i, letter in enumerate(_LETTERS)
        ]
        rows.extend(buttons[i : i + 8] for i in range(0, 32, 8))
        if s["guesses"][p]:
            rows.append([(f"Назвать целиком · {s['guesses'][p]}", "input")])
        if s.get("_typing"):
            status.append(
                f"Введи ответ целиком · {_length(s['word'])}.\n"
                "«Моё слово» покажет черновик только тебе. «Выбрать одну букву» отменит ввод."
            )
        elif s["guesses"][p]:
            if not s["last"]:
                status.append(
                    "Нажми букву. За каждое совпадение получишь очко, потом ход соперника. "
                    "Побеждает тот, у кого больше очков.\n"
                    "Знаешь ответ? Нажми «Назвать слово». Есть 2 попытки."
                )
            else:
                status.append(
                    "Нажми букву, чтобы проверить её сразу, или «Назвать слово» для ответа целиком. "
                    f"Попыток на слово · {s['guesses'][p]}."
                )
        else:
            status.append("Нажми букву. Попытки назвать слово закончились.")
    else:
        status.append(f"Итог  {scores(s)}")
    return View("\n".join(filter(None, status)), rows, grid, [s["topic"], f"Очки  {scores(s)}"])


LETTERS = Game(
    "letters",
    "Буквенная охота",
    "🔤",
    "word",
    "Открывай буквы за очки или назови всё слово.",
    "Нажми букву. Каждое её появление даёт очко. Вместо буквы можешь назвать слово целиком "
    "дважды за партию. За разгадку получишь по очку за каждую скрытую букву и бонус +1. "
    "Ход всегда переходит сопернику. Побеждает лидер по очкам, даже если разгадал другой. Е = Ё.",
    _letters_new,
    _letters_view,
    _letters_play,
)


# The two initial letters never overlap with public hints. A miss opens the next
# lock independently of the attempted letters. Players must share their clues.
_KEY_CARDS = tuple(card for card in CLUES if 5 <= len(card[0]) <= 7)


def _keys_new() -> State:
    answer, hint_a, hint_b, shared = RNG.choice(_KEY_CARDS)
    return {
        "word": answer,
        "hints": [hint_a, hint_b, shared],
        "positions": RNG.sample(range(len(answer)), 5),
        "attempts": [],
        "turn": 0,
        "started": int(time()),
    }


def _keys_private(s: State, p: int, action: str) -> str:
    check(s, p, on_turn=False)
    if action != "?key":
        reject()
    slot = s["positions"][p]
    return (
        f"Ключ {SEAT[p]} · {s['hints'][p]}\n"
        f"Буква № {slot + 1} · {s['word'][slot].upper()}.\n"
        "Поделись подсказкой с напарником."
    )


def _keys_play(s: State, p: int, action: str) -> None:
    check(s, p)
    guess = _read(action)
    target = s["word"]
    if len(guess) != len(target):
        raise Invalid(f"Нужно слово из {len(target)} букв. Попытка не потрачена.")
    if _key(guess) in {_key(w) for w in s["attempts"]}:
        raise Invalid("Такое слово уже было. Введи другое, попытка не потрачена.")

    s["attempts"].append(guess)
    if _key(guess) == _key(target):
        seconds = max(0, int(time()) - s["started"])
        s["bonus"] = max(0, 60 - seconds)
        s["points"] = 100 - 20 * (len(s["attempts"]) - 1) + s["bonus"]
        s["result"] = 3
    elif len(s["attempts"]) == 4:
        s["result"] = 4
    else:
        s["turn"] = 1 - p


def _keys_view(s: State) -> View:
    answer = s["word"].upper()
    past = s["attempts"]
    count = len(past)
    done = "result" in s
    opened = s["positions"][2 : 2 + count]
    lock = [letter if done or slot in opened else "·" for slot, letter in enumerate(answer)]
    grid = [["🔑", *["🟩" + c if c != "·" else "" for c in lock]]]
    for i, word in enumerate(past):
        grid.append([SEAT[i % 2], *["⬜" + c for c in word.upper()]])
    if done:
        points = s.get("points", 0)
        suffix = (
            "очков"
            if 11 <= points % 100 <= 14
            else {1: "очко", 2: "очка", 3: "очка", 4: "очка"}.get(points % 10, "очков")
        )
        points_line = f"Команда  ·  {points} {suffix}"
        return View(
            f"Загадано слово «{answer}». Попыток · {count} из 4.\n{points_line}",
            grid=grid,
            lines=[points_line, f"За скорость  +{s.get('bonus', 0)}"],
        )
    clue = f"💡 {s['hints'][2]}" if count >= 2 else "🔑 Открой «Мой ключ» и поделись подсказкой."
    progress = f"Попытка {count + 1} из 4"
    status = f"{progress}  ·  {len(answer)} букв"
    if past:
        status = (
            f"«{past[-1]}» не подошло. Открыта ещё одна буква.\n"
            f"{status}  ·  {' '.join(lock).replace('·', '□')}\n{clue}"
        )
    else:
        status += (
            "\nУгадайте одно слово вместе. Кнопка «Мой ключ» покажет каждому свою букву и подсказку. "
            "Обменяйтесь ими в чате. Отвечайте по очереди."
        )
    rows = [[("🔑 Мой ключ", "?key"), ("Назвать слово", "input")]]
    return View(status, rows, grid, [f"{progress}  ·  {100 - 20 * count} очков", clue])


KEYS = Game(
    "keys",
    "Два ключа",
    "🔑",
    "word",
    "Сравните личные подсказки и угадайте общее слово.",
    "Открой «Мой ключ» и поделись буквой и подсказкой с напарником. Угадывайте слово "
    "по очереди. У вас 4 попытки. Ошибка открывает букву, вторая даёт ещё подсказку. Е = Ё.\n"
    "Разгадка даёт 100 очков. Каждая ошибка отнимает 20. За каждую оставшуюся секунду "
    "первой минуты получите ещё по очку.",
    _keys_new,
    _keys_view,
    _keys_play,
    _keys_private,
)
