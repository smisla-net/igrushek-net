"""Association, clue and letter rounds with individually confirmed answers."""

from secrets import SystemRandom
from time import time

from app.locales.resources import compose, source
from app.model import Game, Invalid, State, View

from . import wordsets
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


def _read(state: State, action: str) -> str:
    if not action.startswith("text:"):
        reject()
    word = action[5:].strip()
    if len(word) < wordsets.minimum(state) or not wordsets.valid(state, word.lower()):
        raise Invalid(source("duels.wave keys letters clues.enter_one_word_of_2"))
    return word.lower()


def _length(word: str) -> str:
    # All accepted answers are between 2 and 20 letters.
    return f"{len(word)} " + (
        compose("duels_words.length") if len(word) <= 4 else compose("duels_words.length_2")
    )


def _wave_new() -> State:
    return dict(simultaneous(), pair=list(RNG.choice(SEEDS)), used=[])


def _wave_play(s: State, p: int, action: str) -> None:
    available(s, p)
    word = _read(s, action)
    if _key(word) in {_key(w) for w in [*s["used"], *s["pair"]]}:
        raise Invalid(source("duels.wave.that_word_has_already_appeared"))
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
    return "\n".join([source("duels.wave.no_repeats"), *pairs])


def _wave_view(s: State) -> View:
    left, right = s["pair"]
    step = s["rounds"] + 1
    answers = f"① {left}   ·   ② {right}"
    if "result" in s:
        event = (
            compose("duels_words.wave_view_line").format(value1=s["rounds"])
            if s["result"] == 3
            else source("duels.wave.no_match_in_4_rounds")
        )
        return View(f"{event}\n{answers}", lines=[left.upper(), right.upper(), event])
    rows = [[(source("duels.wave.my_word"), "input")]]
    if s["used"]:
        topic = compose("duels_words.wave_view_line_2").format(answers=answers)
        rows.append([(source("duels.wave.past_words"), "?past")])
    else:
        topic = compose("duels_words.wave_view_line_3").format(left=left, right=right)
    question = (
        source("duels.wave.no_hints_a_match_wins")
        if not s["used"]
        else source("duels.wave.no_repeats_what_new_russian")
    )
    status = compose("duels_words.wave_view_line_4").format(step=step, topic=topic, question=question)
    if any(word is not None for word in s["pending"]):
        status += compose("duels_words.wave_view")
    lines = [left.upper(), right.upper(), compose("duels_words.wave_view_line_5").format(step=step)]
    return View(status, rows, lines=lines)


WAVE = Game(
    "wave",
    source("games.duels.wave.title"),
    "🌊",
    "coop",
    source("games.duels.wave.summary"),
    source("games.duels.wave.rules"),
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
    guess = _read(s, action)
    answer = s["cards"][len(s["cleared"])][0]
    if _key(guess) in s["misses"]:
        raise Invalid(source("duels.clues.already_tried_enter_a_different"))
    accepted = wordsets.clue_answers(answer, s.get("_lexicon", "ru"))
    solved = next((word for word in accepted if _key(word) == _key(guess)), None)
    got_it = solved is not None
    s["turn"] = 1 - p
    if not got_it and s["revealed"] < 3:
        s["misses"].append(_key(guess))
        s["revealed"] += 1
        s["last"] = compose("duels_words.clues_play_line").format(guess=guess)
        return
    s["last"] = compose("duels_words.clues_play_line_2").format(
        value1=compose("duels_words.right") if got_it else compose("duels_words.wrong"),
        answer=solved or answer,
    )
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
    score = compose("duels_words.clues_view_line").format(value1=3 - sum(s["cleared"]))
    if "result" in s:
        score = compose("duels_words.clues_view_line_2").format(value1=sum(s["cleared"]), count=count)
        reason = (
            compose("duels_words.clues_view") if s["result"] == 3 else compose("duels_words.clues_view_2")
        )
        return View(f"{s['last']}\n{score}. {reason}", grid=[progress[:count]], lines=[score])
    hints = s["cards"][count][1 : s["revealed"] + 1]
    length = _length(s["cards"][count][0])
    question = compose("duels_words.clues_view_line_3").format(
        value1=count + 1, length=length, value3=4 - s["revealed"]
    )
    if count == 0 and s["revealed"] == 1:
        question = compose("duels_words.clues_view_3") + question
    status = "\n".join(filter(None, (s["last"], question, *(f"• {h}" for h in hints))))
    return View(
        status,
        [[(source("duels.clues.guess_word"), "input")]],
        [progress],
        [score, compose("duels_words.clues_view_line_4").format(value1=s["revealed"]), hints[-1]],
    )


CLUE_GAME = Game(
    "clues",
    source("games.duels.clues.title"),
    "💡",
    "word",
    source("games.duels.clues.summary"),
    source("games.duels.clues.rules"),
    _clues_new,
    _clues_view,
    _clues_play,
)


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
            raise Invalid(source("duels.letters.no_whole_word_guesses_left"))
        guess = _read(s, action)
        if len(guess) != len(target):
            raise Invalid(compose("duels_words.letters_play_line").format(value1=_length(target)))
        s["guesses"][p] -= 1
        if _key(guess) == target:
            remaining = sum(letter not in s["tried"] for letter in target)
            s["scores"][p] += remaining + 1
            s["last"] = compose("duels_words.letters_play_line_2").format(
                value1=SEAT[p], value2=remaining + 1
            )
            s["result"] = winner(*s["scores"])
            return
        s["last"] = compose("duels_words.letters_play_line_3").format(value1=SEAT[p], guess=guess)
    elif action.startswith("l"):
        alphabet = wordsets.pad(s)
        letter = alphabet[numbered(action[1:], range(len(alphabet)))]
        if letter in s["tried"]:
            raise Invalid(source("duels.letters.letter_already_tried_pick_another"))
        s["tried"] += letter
        points = target.count(letter)
        s["scores"][p] += points
        s["last"] = f"{SEAT[p]} · {letter.upper()}  ·  " + (
            f"+{points}" if points else compose("duels_words.letters_play")
        )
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
            for i, letter in enumerate(wordsets.pad(s))
        ]
        width = (len(buttons) + 3) // 4
        rows.extend(buttons[i : i + width] for i in range(0, len(buttons), width))
        if s["guesses"][p]:
            rows.append(
                [(compose("duels_words.letters_view_line").format(value1=s["guesses"][p]), "input")]
            )
        if s.get("_typing"):
            status.append(compose("duels_words.letters_view_line_2").format(value1=_length(s["word"])))
        elif s["guesses"][p]:
            if not s["last"]:
                status.append(compose("duels_words.letters_view"))
            else:
                status.append(compose("duels_words.letters_view_line_3").format(value1=s["guesses"][p]))
        else:
            status.append(source("duels.letters.tap_a_letter_no_whole"))
    else:
        status.append(compose("duels_words.letters_view_line_4").format(value1=scores(s)))
    return View(
        "\n".join(filter(None, status)),
        rows,
        grid,
        [s["topic"], compose("duels_words.letters_view_line_5").format(value1=scores(s))],
    )


LETTERS = Game(
    "letters",
    source("games.duels.letters.title"),
    "🔤",
    "word",
    source("games.duels.letters.summary"),
    source("games.duels.letters.rules"),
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
    return compose("duels_words.keys_private_line").format(
        value1=SEAT[p], value2=s["hints"][p], value3=slot + 1, value4=s["word"][slot].upper()
    )


def _keys_play(s: State, p: int, action: str) -> None:
    check(s, p)
    guess = _read(s, action)
    target = s["word"]
    if len(guess) != len(target):
        raise Invalid(compose("duels_words.keys_play_line").format(value1=len(target)))
    if _key(guess) in {_key(w) for w in s["attempts"]}:
        raise Invalid(source("duels.keys.word_already_tried_enter_another"))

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
            compose("duels_words.keys_view")
            if 11 <= points % 100 <= 14
            else {
                1: compose("duels_words.keys_view_2"),
                2: compose("duels_words.keys_view_3"),
                3: compose("duels_words.keys_view_3"),
                4: compose("duels_words.keys_view_3"),
            }.get(points % 10, compose("duels_words.keys_view"))
        )
        points_line = compose("duels_words.keys_view_line").format(points=points, suffix=suffix)
        return View(
            compose("duels_words.keys_view_line_2").format(
                answer=answer, count=count, points_line=points_line
            ),
            grid=grid,
            lines=[points_line, compose("duels_words.keys_view_line_3").format(value1=s.get("bonus", 0))],
        )
    clue = f"💡 {s['hints'][2]}" if count >= 2 else source("duels.keys.tap_my_key_and_share")
    progress = compose("duels_words.keys_view_line_4").format(value1=count + 1)
    status = compose("duels_words.keys_view_line_5").format(progress=progress, value2=len(answer))
    if past:
        status = compose("duels_words.keys_view_line_6").format(
            value1=past[-1], status=status, value3=" ".join(lock).replace("·", "□"), clue=clue
        )
    else:
        status += compose("duels_words.keys_view_4")
    rows = [
        [
            (source("duels.keys.my_key"), "?key"),
            (source("duels.wave keys letters clues.guess_word"), "input"),
        ]
    ]
    return View(
        status,
        rows,
        grid,
        [
            compose("duels_words.keys_view_line_7").format(progress=progress, value2=100 - 20 * count),
            clue,
        ],
    )


KEYS = Game(
    "keys",
    source("games.duels.keys.title"),
    "🔑",
    "word",
    source("games.duels.keys.summary"),
    source("games.duels.keys.rules"),
    _keys_new,
    _keys_view,
    _keys_play,
    _keys_private,
)
