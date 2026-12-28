"""Check public documentation against the game registry, without a database."""

import re
import subprocess
import sys
from pathlib import Path

from app.catalog import GAMES, TRAIN

ROOT = Path(__file__).resolve().parents[1]


def test_catalog_matches_registry():
    text = (ROOT / "CATALOG.md").read_text(encoding="utf-8")
    rows = re.findall(r"\*\*(.+?)\*\* \| `(\w+)` \| .+? \| (Да|Нет)$", text, re.MULTILINE)
    assert sorted(key for _, key, _ in rows) == sorted(GAMES)
    assert {key for _, key, training in rows if training == "Да"} == TRAIN
    for title, key, _ in rows:
        assert title == GAMES[key].title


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
