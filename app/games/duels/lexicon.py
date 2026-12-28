"""Puzzle answers stay the same for both players, regardless of UI language."""

from app.locales.resources import read

_bank = read("shared", "words")
_clues = read("ru", "clues")
CLUES = tuple((word, *(_clues[key] for key in hints)) for word, *hints in _bank["clues"])
TOPICS = _bank["topics"]
SEEDS = tuple(map(tuple, _bank["seeds"]))
