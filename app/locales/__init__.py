"""Request-local presentation. Shared cards keep the language of their invitation."""

from contextlib import contextmanager
from contextvars import ContextVar
from functools import cache

from app.model import View

from .resources import phrases, read

EXAMPLES = read("ru", "examples")
_UI = phrases("ui")

LANGUAGES = {"ru": "Русский", "en": "English", "zh": "简体中文"}
_current = ContextVar("locale", default="ru")
language = _current.get


def detect(code):
    primary = (code or "ru").lower().replace("_", "-").split("-")[0]
    return primary if primary in LANGUAGES else "en"


@contextmanager
def using(lang):
    token = _current.set(detect(lang))
    try:
        yield
    finally:
        _current.reset(token)


def tr(ru, en, zh):
    return {"ru": ru, "en": en, "zh": zh}[language()]


@cache
def games():
    from . import boards, duels, tactics

    return {key: module for module in (boards, duels, tactics) for key in module.COPY}


def title(game):
    return game.title if language() == "ru" else games()[game.key].COPY[game.key][language()][0]


def summary(game):
    return game.summary if language() == "ru" else games()[game.key].COPY[game.key][language()][1]


def rules(game):
    return game.rules if language() == "ru" else games()[game.key].COPY[game.key][language()][2]


def example(key):
    return EXAMPLES[key] if language() == "ru" else games()[key].COPY[key][language()][3]


def translate(key, text):
    if language() == "ru" or not text:
        return text
    return games()[key].translate(key, str(text), language())


def local_view(key, view):
    if language() == "ru":
        return view

    def tx(s):
        return translate(key, str(s))

    return View(
        tx(view.status),
        [[(tx(label), action) for label, action in row] for row in view.rows],
        [[tx(cell) for cell in row] for row in view.grid],
        [tx(line) for line in view.lines],
        view.coords,
    )


def t(source, *values):
    """Translate only known templates. User data is inserted afterwards."""
    lang = language()
    entry = _UI.get(source)
    fmt = source if lang == "ru" or entry is None else entry[0 if lang == "en" else 1]
    return fmt.format(*values) if values else fmt
