"""Localize resolved player-facing strings without reading either player's hidden state."""

import re
from functools import cache
from string import Formatter

from app.games.tactics import GAMES, mines

from .resources import cards, dialogue, phrases, read

COPY = cards("tactics")
_SOURCES = {game.key: game for game in GAMES}
_MESSAGES = dialogue("tactics", skip=("private_rules",))
_COMMON = _MESSAGES.pop("common")
PRIVATE_RULES = {lang: read(lang, "tactics")["private_rules"] for lang in ("en", "zh")}
FACTS = [(source, *pair) for source, pair in phrases("facts").items()]

_FIELDS = {
    "n": r"[+−-]?\d+",
    "m": r"[+−-]?\d+",
    "a": r"[А-Е][1-6]",
    "b": r"[А-Е][1-6]",
    "p": "[①②]",
    "q": "[①②]",
    "token": "[🔵🟠]",
    "letter": r"[А-ЯЁA-Z\u4e00-\u9fff]",
    "word": r"[А-ЯЁA-Z\u4e00-\u9fff]{5}",
    "boat": "[АБВ]",
}
_FERRY_LABELS = dict(zip("АБВ", "ABC", strict=True))
_RUSSIAN = re.compile("[а-яё]")
_FERRIES = re.compile(r"(?<![А-Яа-я])([АБВ])(?![А-Яа-я0-9])")


@cache
def _catalogue(key):
    """Compile bounded numeric, role and coordinate slots once, outside the game loop."""
    fixed = {}
    templates = []
    entries = [*_COMMON, *_MESSAGES[key]]
    if key == "fake":
        entries.extend(FACTS)
    for ru, en, zh in sorted(entries, key=lambda row: len(row[0]), reverse=True):
        if "{" not in ru:
            fixed[ru] = (en, zh)
            continue
        pattern = "".join(
            re.escape(fragment) + (f"(?P<{name}>{_FIELDS[name]})" if name else "")
            for fragment, name, _, _ in Formatter().parse(ru)
        )
        templates.append((re.compile(pattern), (en, zh)))
    return fixed, re.compile("|".join(map(re.escape, fixed))), templates


def translate(key: str, text: str, lang: str) -> str:
    """Translate rendered prose only. Keep coordinates, puzzle letters and anonymous seats intact."""
    if not text or lang not in ("en", "zh") or key not in COPY:
        return text
    if key == "mines" and text == mines.PRIVATE_RULES:
        return PRIVATE_RULES[lang]
    if key == "ferry" and text in _FERRY_LABELS:
        return _FERRY_LABELS[text]
    if not _RUSSIAN.search(text):
        return text
    game = _SOURCES[key]
    for index, original in enumerate((game.title, game.summary, game.rules)):
        if text == original:
            return COPY[key][lang][index]
    slot = int(lang == "zh")
    fixed, pattern, templates = _catalogue(key)
    if text in fixed:
        return fixed[text][slot]
    result = text
    for dynamic, translations in templates:
        result = dynamic.sub(
            lambda match, target=translations[slot]: target.format(**match.groupdict()), result
        )
    result = pattern.sub(lambda match: fixed[match[0]][slot], result)
    if key == "ferry":
        result = _FERRIES.sub(lambda match: _FERRY_LABELS[match[0]], result)
    # Unknown prose is handled by the outer UI. Avoid returning a half-translated sentence.
    if result == text or _RUSSIAN.search(result):
        return text
    return result.replace("«", "“" if lang == "en" else "「").replace("»", "”" if lang == "en" else "」")
