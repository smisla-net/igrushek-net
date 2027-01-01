"""Check public documentation against the game registry, without a database."""

import re
import subprocess
import sys
from pathlib import Path

import pytest

from app import locales as loc
from app.catalog import GAMES, TRAIN

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    ("lang", "suffix", "yes", "no"),
    [("ru", "", "Да", "Нет"), ("en", ".en", "Yes", "No"), ("zh", ".zh-CN", "是", "否")],
)
def test_catalog_matches_registry(lang, suffix, yes, no):
    text = (ROOT / f"CATALOG{suffix}.md").read_text(encoding="utf-8")
    guide = re.escape(f"docs/games{suffix}.md")
    rows = re.findall(
        rf"\[\*\*(.+?)\*\*\]\({guide}#(\w+)\) \| `\2` \| (.+?) \| (.+)$", text, re.MULTILINE
    )
    assert sorted(key for _, key, _, _ in rows) == sorted(GAMES)
    with loc.using(lang):
        for title, key, summary, training in rows:
            game = GAMES[key]
            assert (title, summary) == (loc.title(game), loc.summary(game))
            assert training == (yes if key in TRAIN else no)


def test_engine_imports_do_not_load_transport_or_database():
    # A fresh interpreter keeps other tests' imports out of this check.
    probe = """
import sys
import app.catalog

unexpected = {"app.db", "app.delivery", "asyncpg", "aiogram", "PIL"} & sys.modules.keys()
if unexpected:
    raise RuntimeError(sorted(unexpected))
"""
    subprocess.run([sys.executable, "-B", "-c", probe], cwd=ROOT, check=True)
