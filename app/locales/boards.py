"""Localize only the public strings emitted by boards and arcade.

The catalogue is static. Gameplay phrases have narrow slots for public numbers,
symbols and moves. No board, solution, user name or callback is read here.
"""

import re
from string import Formatter

from .resources import cards, lookup, phrases

COPY = cards("boards")
type _Phrases = dict[str, tuple[str, str]]


# Only these public values can be interpolated into localized strings. In
# particular, do not treat arbitrary player text as a move or a square.
_SLOTS = {
    "n": r"[0-9]+",
    "score": r"[-−]?[0-9]+",
    "mark": "[❌⭕🔴🟡⚫⚪]",
    "sq": "[a-h][1-8]",
    "seat": "[①②]",
    "king": "[♔♚]",
    "piece": "[⚪⚫♕♛]",
    "san": r"(?:O-O(?:-O)?|[KQRBN]?[a-h]?[1-8]?x?[a-h][1-8](?:=[QRBN])?)[+#]?",
    "arrow": "[↑→↓←]",
    "head": "[🔵🟠]",
}
_RUSSIAN = re.compile("[А-Яа-яЁё]")
_SENTENCES = re.compile(r"(?<=[.!]) +")
type _Patterns = list[tuple[re.Pattern, tuple[str, str]]]


def _compile(phrases: _Phrases) -> tuple[_Phrases, _Patterns]:
    plain: _Phrases = {}
    patterns: _Patterns = []
    for source, targets in phrases.items():
        if "{" in source:
            parts = []
            for literal, slot, _, _ in Formatter().parse(source):
                parts.append(re.escape(literal))
                if slot:
                    parts.append(f"({_SLOTS[slot]})")
            patterns.append((re.compile("".join(parts)), targets))
        else:
            plain[source] = targets
            # Shared and personal prompts use the same imperative. The player
            # who is waiting sees the same action qualified by "on your turn".
            en, zh = targets
            tap = lookup("ru", "play.tap_prefix")
            action = lookup("en", "play.tap_prefix")
            if source.startswith(tap) and en.startswith(action):
                plain[lookup("ru", "play.on_turn_prefix") + source.removeprefix(tap)] = (
                    lookup("en", "play.on_turn_prefix") + en.removeprefix(action),
                    lookup("zh", "play.on_turn_prefix") + zh,
                )
    return plain, patterns


_SHARED = _compile(phrases("boards", "common"))
_TABLES = {
    **dict.fromkeys(
        ("ttt", "tttfour", "tttfive", "gomoku", "echo", "misere"), _compile(phrases("boards", "marks"))
    ),
    **dict.fromkeys(("draughts", "giveaway", "pool"), _compile(phrases("boards", "draughts"))),
    "four": _compile(phrases("boards", "four")),
    "boxes": _compile(phrases("boards", "boxes")),
    "reversi": _compile(phrases("boards", "reversi")),
    "chess": _compile(phrases("boards", "chess")),
    "snake": _compile(phrases("boards", "snake")),
    "merge": _compile(phrases("boards", "merge")),
    "slide": _compile(phrases("boards", "slide")),
    "pipes": _compile(phrases("boards", "pipes")),
    "sudoku": _compile(phrases("boards", "sudoku")),
}


def _phrase(key: str, text: str, index: int) -> str | None:
    if not _RUSSIAN.search(text):
        return text
    for plain, patterns in (_TABLES[key], _SHARED):
        if text in plain:
            return plain[text][index]
        for pattern, localized in patterns:
            if match := pattern.fullmatch(text):
                return localized[index].format(*match.groups())
    return None


def translate(key: str, text: str, lang: str) -> str:
    """Preserve untouched grids, actions, unknown text and the two seat markers."""
    if lang not in ("en", "zh") or key not in _TABLES or not _RUSSIAN.search(text):
        return text
    index = 0 if lang == "en" else 1
    lines = []
    for line in text.split("\n"):
        phrases = []
        for source in _SENTENCES.split(line):
            localized = _phrase(key, source, index)
            # Reversi and giveaway add a period to the end note when it
            # precedes a second line. The same note doubles as a banner label.
            if localized is None and key in ("reversi", "giveaway") and source.endswith("."):
                note = _phrase(key, source[:-1], index)
                if note:
                    localized = note + (".", "。")[index]
            if localized is None:
                return text
            phrases.append(localized)
        lines.append((" " if lang == "en" else "").join(phrases))
    return "\n".join(lines)
