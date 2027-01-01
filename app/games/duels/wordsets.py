"""Deal one vocabulary per match, independent of the viewer's interface language.

Russian and older games keep their original deal. In Chinese the shared pad
is built for a group of possible solutions *before* choosing the answer.
No private guess, letter position or hint influences the layout.
"""

import re
from secrets import SystemRandom
from string import ascii_lowercase

from app.games.duels.lexicon import CLUES
from app.locales.resources import read
from app.model import State

RNG = SystemRandom()
BANK = read("shared", "mini_decks")
_CHARS = {"ru": re.compile("[а-яё]"), "en": re.compile("[a-z]"), "zh": re.compile(r"[\u4e00-\u9fff]")}
LETTERS = "абвгдежзийклмнопрстуфхцчшщъыьэюя"
_WORDS = {"wave", "keys", "letters", "clues"}


def clue_answers(answer: str, lang: str) -> tuple[str, ...]:
    """Only Three Clues allows curated equivalents of the advertised length."""
    return (answer, *BANK["clue_alternatives"][lang].get(answer, ()))


def _cards(index):
    """Use only clues whose answer makes sense in the selected language."""
    for original, *hints in CLUES:
        answers = BANK["answers"].get(original)
        if answers and answers[index]:
            yield answers[index], *hints


_CARDS = {"en": tuple(_cards(0)), "zh": tuple(_cards(1))}
_PHRASE_HINTS = read("ru", "mini_phrases")
_PHRASES = tuple(
    (word, *(_PHRASE_HINTS[k] for k in hints))
    for rows in BANK["phrases"].values()
    for word, *hints in rows
)
_HAN = "".join(
    dict.fromkeys(
        char
        for word, *_ in (*_CARDS["zh"], *_PHRASES)
        for spelling in clue_answers(word, "zh")
        for char in spelling
    )
)
_PAD_SIZE = 24


def minimum(state: State) -> int:
    return 1 if state.get("_lexicon") == "zh" and "pair" in state else 2


def valid(state: State, word: str) -> bool:
    alphabet = _CHARS[state.get("_lexicon", "ru")]
    return 0 < len(word) <= 20 and all(alphabet.fullmatch(c) for c in word)


def pad(state: State) -> str:
    if state.get("_lexicon") == "zh":
        if "cleared" in state:
            return state["_pads"][len(state["cleared"])]
        return state["_pad"]
    return ascii_lowercase if state.get("_lexicon") == "en" else LETTERS


def _pad(words):
    chars = set("".join(words))
    # Alphabetical order or concatenating clues in order would make some
    # answers visible as a run of buttons. Shuffle once, never per render.
    size = max(_PAD_SIZE, len(chars))
    chars.update(RNG.sample(sorted(set(_HAN) - chars), size - len(chars)))
    return "".join(RNG.sample(sorted(chars), size))


def _chinese_cards(cards, count):
    pads, result = [], []
    remaining = list(cards)
    for _ in range(count):
        # Prefer decoys of the same length. Sampling the solution from the
        # resulting group keeps the button set independent of the winner.
        length = len(RNG.choice(remaining)[0])
        candidates = [card for card in cards if len(card[0]) == length]
        # Already solved words may stay as decoys but cannot be picked again.
        available = [card for card in candidates if card in remaining]
        anchor = RNG.choice(available)
        candidates.remove(anchor)
        sample = RNG.sample(candidates, min(len(candidates), _PAD_SIZE // length - 1))
        # Keep every accepted spelling on the same 24-key pad. Select a
        # group before drawing the answer so decoys get their variants too.
        group, letters = [], set()
        for card in (anchor, *sample):
            combined = letters.union("".join(clue_answers(card[0], "zh")))
            if len(combined) <= _PAD_SIZE:
                group.append(card)
                letters = combined
        buttons = _pad(letters)
        chosen = RNG.choice([card for card in group if card in remaining])
        remaining.remove(chosen)
        result.append(list(chosen))
        pads.append(buttons)
    return result, pads


def localize(state: State, key: str, lang: str) -> None:
    """Replace only content, retaining all counters and the ordinary rules."""
    if lang not in _CARDS or key not in _WORDS:
        return
    state["_lexicon"] = lang
    han = lang == "zh"
    if key == "wave":
        seeds = BANK["wave"][lang]
        if han:
            pairs, characters = RNG.choice(seeds)
            state["pair"] = RNG.choice(pairs.split("|")).split()
            state["_pad"] = _pad(characters)
        else:
            state["pair"] = RNG.choice(seeds.split("; ")).split()
    elif key == "letters":
        topic = RNG.choice(list(BANK["topics"]))
        choices = BANK["topics"][topic][int(han)].split()
        if han:
            state["_pad"] = _pad(choices)
        state.update(topic=topic, word=RNG.choice(choices))
    elif key == "clues":
        if han:
            state["cards"], state["_pads"] = _chinese_cards(_CARDS[lang], 5)
        else:
            state["cards"] = [list(card) for card in RNG.sample(_CARDS[lang], 5)]
    elif key == "keys":
        if han:
            cards, pads = _chinese_cards(_PHRASES, 1)
            card, state["_pad"] = cards[0], pads[0]
        else:
            card = RNG.choice([card for card in _CARDS[lang] if 5 <= len(card[0]) <= 7])
        word, *hints = card
        state.update(word=word, hints=hints, positions=RNG.sample(range(len(word)), 5))
