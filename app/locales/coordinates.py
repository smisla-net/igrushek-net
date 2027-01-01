"""A shared board and both private charts must use the same square names."""

import re

MAPS = frozenset(("fleet", "radio", "capture", "courier", "trail", "dig", "stars", "mines"))
_RU = "АБВГДЕЖЗ"
_LATIN = "ABCDEFGH"
_COLUMN = re.compile(r"(?<![A-Za-zА-Яа-яЁё])([А-З])(?=[1-8](?!\d))")
_FILES = str.maketrans(_RU, _LATIN)
_RADAR = " ".join(_RU[:6])


def new_axis(key, language):
    return "latin" if key in MAPS and language in ("en", "zh") else None


def alphabet(axis):
    if axis == "chess":
        return "abcdefgh"
    if axis == "chess_flip":
        return "hgfedcba"
    return _LATIN if axis == "latin" else _RU


def rank(axis, row, size):
    return size - row if axis == "chess" else row + 1


def notation(text, axis):
    """Convert only finished game text, after translation and before inserting user names.

    Game state, replay logs and translation templates keep their canonical
    Cyrillic coordinates. Neither callback payloads nor player names pass here.
    """
    if axis != "latin":
        return text
    text = text.replace(_RADAR, _RADAR.translate(_FILES))
    return _COLUMN.sub(lambda m: m[0].translate(_FILES), text)
