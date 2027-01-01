"""Static translation checks plus real rendering with independent request locales."""

import ast
import json
import re
from pathlib import Path
from string import Formatter

import pytest

from app import locales
from app.catalog import ALL
from app.games.tactics.fake import CARDS
from app.locales import EXAMPLES, resources

ROOT = Path(resources.__file__).parent
LANGS = ("ru", "en", "zh")


def fields(text):
    return sorted(name for _, name, *_ in Formatter().parse(text) if name is not None)


def check_entries(ref, ru, en, zh):
    if isinstance(ru, dict):
        assert ru.keys() == en.keys() == zh.keys(), ref
        for key in ru:
            check_entries(f"{ref}.{key}", ru[key], en[key], zh[key])
    else:
        assert ru.strip() and en.strip() and zh.strip(), ref
        if ref == "club.week_range":
            # Each locale uses a different combination of date parts.
            return
        assert fields(en) == fields(zh), ref
        if (
            ref.split(".")[0] in {"play", "club", "admin", "commands", "ui", "pets", "games"}
            and ref != "play.attempt"
        ):
            assert fields(ru) == fields(en), ref


def test_resource_parity():
    files = [{p.stem for p in (ROOT / lang).glob("*.json")} for lang in LANGS]
    assert files[0] == files[1] == files[2]
    for name in files[0]:
        check_entries(name, *(resources.read(lang, name) for lang in LANGS))


def test_game_coverage():
    games = resources.read("ru", "games")
    keys = [key for section in games.values() for key in section]
    assert sorted(keys) == sorted(game.key for game in ALL) == sorted(EXAMPLES)
    assert set(resources.read("ru", "facts").values()) == {line for card in CARDS for line in card}


def test_reject_duplicate_keys():
    with pytest.raises(ValueError, match="Duplicate translation key"):
        json.loads('{"menu":{"start":"A","start":"B"}}', object_pairs_hook=resources._unique)


def test_message_references_and_templates():
    """Even rarely reached branches must load their templates with matching arguments."""
    for path in ROOT.parent.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for call in ast.walk(tree):
            if not isinstance(call, ast.Call) or not call.args:
                continue
            fn = call.func
            is_format = isinstance(fn, ast.Attribute) and fn.attr == "format"
            target = fn.value if is_format else call
            if not isinstance(target, ast.Call) or not target.args:
                continue
            func = ast.unparse(target.func)
            if func not in ("msg", "loc.msg", "source", "compose"):
                continue
            ref = target.args[0]
            if not isinstance(ref, ast.Constant):
                continue
            if func in ("msg", "loc.msg"):
                for lang in LANGS:
                    fmt = resources.lookup(lang, ref.value)
                    if not is_format:
                        check_args(call.args[1:], call.keywords, fmt, ref.value)
            else:
                fmt = getattr(resources, func)(ref.value)
                if is_format:
                    check_args(call.args, call.keywords, fmt, ref.value)


def check_args(args, kwargs, fmt, ref):
    if any(isinstance(a, ast.Starred) for a in args):
        return
    keys = {x.arg for x in kwargs}
    if None in keys:
        return
    names = fields(fmt)
    assert names.count("") <= len(args), ref
    for name in names:
        if name.isdecimal():
            assert int(name) < len(args), ref
        elif name:
            assert name.partition(".")[0] in keys, ref


def test_no_embedded_user_copy():
    for path in ROOT.parent.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if node.value == "абвгдежзийклмнопрстуфхцчшщъыьэюя":
                    continue
                assert not re.search("[а-яё]{3,}|[一-龥]", node.value), (path, node.lineno)


def test_nested_locales_do_not_change_the_engine_or_leak_to_other_requests():
    with locales.using("zh-CN"):
        label = locales.msg("ui.host")
        with locales.using("en"):
            assert label != locales.msg("ui.host")
            assert resources.source("ui.host") == " · автор"
        assert locales.msg("ui.host") == label


async def test_bot_command_languages():
    from unittest.mock import AsyncMock

    from app.__main__ import commands

    bot = AsyncMock()
    await commands(bot)
    calls = bot.set_my_commands.await_args_list
    assert [call.kwargs["language_code"] for call in calls] == [None, *LANGS]
    for call in calls:
        lang = call.kwargs["language_code"] or "en"
        items = call.args[0]
        assert len({entry.command for entry in items}) == len(items) == 14
        for entry in items:
            key = entry.command
            if not call.kwargs["language_code"] and key == "settings":
                key = "default_settings"
            assert entry.description == resources.lookup(lang, "commands." + key)
            assert 1 <= len(entry.description) <= 256


def test_help_credit_and_locale_sensitive_artwork():
    from app.graphics import picture
    from app.play import ui

    images = set()
    footers = set()
    for lang in LANGS:
        with locales.using(lang):
            screen = ui.menu({"page": "help", "fav": []}, "x" * 32)
            for key in (
                "ui.who_am_i",
                "mini.tip",
                "mini.help",
                "mini.keys",
                "mini.rich",
                "mini_words.type",
            ):
                assert locales.msg(key) in screen.text
            credit = locales.msg("play.studio")
            assert f'<a href="https://smisla.net/">{credit}</a>' in screen.text
            assert len(screen.text.encode("utf-16-le")) <= 2048
            images.add(picture.cover("Same title"))
            footers.add(picture._small_footer(credit).tobytes())
    assert len(images) == len(footers) == len(LANGS)
