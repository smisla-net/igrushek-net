"""Read bundled UTF-8 catalogues once. Only application constants select files."""

import json
from functools import cache
from pathlib import Path

_ROOT = Path(__file__).parent
_LANGS = ("en", "zh")
_FIELDS = ("title", "summary", "rules", "example")


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate translation key: {key!r}")
        result[key] = value
    return result


@cache
def read(language, name):
    path = _ROOT / language / (name + ".json")
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique)


def _aligned(en, zh):
    if en.keys() != zh.keys():
        raise ValueError(f"Mismatched translations: {en.keys() ^ zh.keys()}")
    return en


def cards(section):
    """Keep the game's existing tuple API independent of JSON field order."""
    en, zh = (read(lang, "games")[section] for lang in _LANGS)
    return {
        key: {
            lang: tuple(table[key][field] for field in _FIELDS)
            for lang, table in (("en", en), ("zh", zh))
        }
        for key in _aligned(en, zh)
    }


def phrases(name, section=None):
    en, zh = (read(lang, name) for lang in _LANGS)
    if section is not None:
        en, zh = en[section], zh[section]
    return {source: (en[source], zh[source]) for source in _aligned(en, zh)}


def dialogue(name, *, skip=()):
    en, zh = (read(lang, name) for lang in _LANGS)
    return {
        group: [(source, *pair) for source, pair in phrases(name, group).items()]
        for group in _aligned(en, zh)
        if group not in skip
    }
