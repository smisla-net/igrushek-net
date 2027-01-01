"""Request-local presentation. Shared cards keep the language of their invitation."""

from contextlib import contextmanager
from contextvars import ContextVar
from functools import cache

from app.model import View

from . import coordinates
from .resources import lookup, phrases, read

EXAMPLES = {
    key: fields["example"] for group in read("ru", "games").values() for key, fields in group.items()
}
_UI = phrases("ui")

LANGUAGES = {lang: lookup(lang, "commands.language_name") for lang in ("ru", "en", "zh")}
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


def msg(ref: str, /, *args, **kwargs) -> str:
    """Render a trusted template. User values are never interpreted as keys."""
    text = lookup(language(), ref)
    return text.format(*args, **kwargs) if args or kwargs else text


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


def local_view(key, view, *, axis=None):
    if language() == "ru" and axis != "latin":
        return view

    def tx(s):
        return coordinates.notation(translate(key, str(s)), axis)

    return View(
        tx(view.status),
        [[(tx(label), action) for label, action in row] for row in view.rows],
        [[tx(cell) for cell in row] for row in view.grid],
        [tx(line) for line in view.lines],
        "latin" if view.coords == "ru" and axis == "latin" else view.coords,
    )


def t(source, *values):
    """Translate only known templates. User data is inserted afterwards."""
    lang = language()
    entry = _UI.get(source)
    fmt = source if lang == "ru" or entry is None else entry[0 if lang == "en" else 1]
    return fmt.format(*values) if values else fmt
