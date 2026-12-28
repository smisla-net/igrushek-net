"""Read the bundled catalogs once. All resource paths are application constants."""

import json
from functools import cache
from pathlib import Path

_ROOT = Path(__file__).parent
_LANGS = ("ru", "en", "zh")
_FIELDS = ("title", "summary", "rules", "example")


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate translation key: {key!r}")
        result[key] = value
    return result


@cache
def read(language: str, name: str) -> dict:
    if language not in (*_LANGS, "shared") or not name.isidentifier():
        raise ValueError("Unknown locale or catalog")
    path = _ROOT / language / (name + ".json")
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique)


@cache
def lookup(language: str, ref: str) -> str:
    file, *path = ref.split(".")
    value = read(language, file)
    for key in path:
        value = value[key]
    if not isinstance(value, str):
        raise TypeError(f"Expected a message at {ref}")
    return value


def source(ref: str) -> str:
    """Canonical engine text is independent of the current viewer's language."""
    return lookup("ru", ref)


def _tables(name, section=None):
    tables = [read(lang, name) for lang in _LANGS]
    if section is not None:
        tables = [table[section] for table in tables]
    for table in tables[1:]:
        if table.keys() != tables[0].keys():
            raise ValueError(f"Mismatched keys in {name}: {table.keys() ^ tables[0].keys()}")
    return tables


def cards(section):
    ru, en, zh = _tables("games", section)
    return {
        key: {
            lang: tuple(table[key][field] for field in _FIELDS)
            for lang, table in (("en", en), ("zh", zh))
        }
        for key in ru
    }


def phrases(name, section=None):
    ru, en, zh = _tables(name, section)
    return {text: (en[key], zh[key]) for key, text in ru.items()}


def dialogue(name, *, skip=()):
    ru, _, _ = _tables(name)
    return {
        group: [(source, *pair) for source, pair in phrases(name, group).items()]
        for group in ru
        if group not in skip
    }


def compose(ref: str) -> str:
    """Get a canonical sentence fragment before matching the completed game line."""
    return lookup("shared", "composition." + ref)
