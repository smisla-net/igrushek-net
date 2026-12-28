import json
from pathlib import Path
from string import Formatter

import pytest

from app.catalog import ALL
from app.games.tactics.fake import CARDS
from app.locales import EXAMPLES, resources

ROOT = Path(resources.__file__).parent


def fields(text):
    return sorted(name for _, name, *_ in Formatter().parse(text) if name is not None)


def check_pair(source, en, zh):
    if isinstance(en, dict):
        assert en.keys() == zh.keys()
        for key in en:
            check_pair(key, en[key], zh[key])
    else:
        assert en.strip() and zh.strip(), source
        assert fields(en) == fields(zh), source


def test_resource_parity():
    files = {f.stem for f in (ROOT / "en").glob("*.json")}
    assert files == {f.stem for f in (ROOT / "zh").glob("*.json")}
    for name in files:
        check_pair(name, resources.read("en", name), resources.read("zh", name))
    for source, translated in resources.read("en", "ui").items():
        assert fields(source) == fields(translated), source


def test_game_coverage():
    games = resources.read("en", "games")
    keys = [key for section in games.values() for key in section]
    assert sorted(keys) == sorted(game.key for game in ALL) == sorted(EXAMPLES)
    assert resources.read("en", "facts").keys() == {line for card in CARDS for line in card}


def test_reject_duplicate_keys():
    with pytest.raises(ValueError, match="Duplicate translation key"):
        json.loads('{"menu":{"start":"A","start":"B"}}', object_pairs_hook=resources._unique)
