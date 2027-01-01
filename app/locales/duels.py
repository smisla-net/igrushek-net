"""Localize already-rendered duel text. No access to the game state or opponents' secrets.

Match whole lines only. In source templates @ captures a number, # a seat, ~ a
literal value (including Russian player input) and * another translatable phrase.
Destinations use positional fields so Chinese can reorder the arguments.
"""

import re

from .resources import cards, dialogue, phrases

COPY = cards("duels")
MESSAGES = dialogue("duels")
CLUES = phrases("clues") | phrases("mini_phrases")

_FIELDS = {"@": r"(\d+)", "#": "([①②])", "~": "(.+?)", "*": "(.+?)"}
_CARD = re.compile("[ВДКТ](?=[♠♥♣♦])")
_RANKS = dict(zip("ВДКТ", "JQKA", strict=True))
_NIM = str.maketrans("АБВ", "ABC")
_ROW = re.compile(r"(?<!\w)[АБВ](?= −?\d)")
_RUSSIAN = re.compile("[а-яёА-ЯЁ]")
_STATIC = {key: {} for key in COPY}
_DYNAMIC = {key: [] for key in COPY}


def _register(games, source, en, zh):
    fields = [char for char in source if char in _FIELDS]
    pattern = None
    if fields:
        pattern = re.compile("".join(_FIELDS.get(char, re.escape(char)) for char in source))
    for key in games:
        if pattern is None:
            _STATIC[key][source] = (en, zh)
        else:
            _DYNAMIC[key].append((pattern, fields, (en, zh)))


for _group, _messages in MESSAGES.items():
    for _item in _messages:
        _register(COPY if _group == "all" else _group.split(), *_item)
for _game in ("clues", "keys"):
    _STATIC[_game].update(CLUES)


def _line(key: str, line: str, column: int) -> str:
    if not _RUSSIAN.search(line):
        return line
    if key == "twenty":
        line = _CARD.sub(lambda m: _RANKS[m[0]], line)
    if key == "nim":
        if line in ("А", "Б", "В"):
            return line.translate(_NIM)
        line = _ROW.sub(lambda m: m[0].translate(_NIM), line)
    if exact := _STATIC[key].get(line):
        return exact[column]
    for pattern, fields, translations in _DYNAMIC[key]:
        if match := pattern.fullmatch(line):
            values = (
                _line(key, value, column) if field == "*" else value
                for field, value in zip(fields, match.groups(), strict=True)
            )
            return translations[column].format(*values)
    return line


def translate(key: str, text: str, lang: str) -> str:
    """Preserve line breaks, literal words, unknown strings and seat markers."""
    if lang not in ("en", "zh") or key not in COPY or not isinstance(text, str) or not text:
        return text
    column = 0 if lang == "en" else 1
    return "\n".join(_line(key, line, column) for line in text.split("\n"))
