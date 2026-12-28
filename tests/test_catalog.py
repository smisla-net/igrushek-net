"""Catalog-wide limits, JPEG integrity, registrations and search affordances."""

import json
import re
from copy import deepcopy
from io import BytesIO

import pytest
from PIL import Image

from app.catalog import ALL, GAMES, TRAIN, search, train
from app.model import Invalid
from app.play import ui


def test_every_offer_fits_one_query():
    assert len(ALL) <= 50
    assert TRAIN <= GAMES.keys()
    assert search("море")[0].key == "fleet"
    assert search("сапер")[0].key == "mines"
    assert search("шахматы")[0].key == "chess"
    assert len(search("")) == len(ALL)
    for row in ui.offers(ALL, "Мария", "abcdefghijkl", {}):
        assert len(row.id.encode()) <= 64


def check_screen(card):
    photo = Image.open(BytesIO(card.image))
    assert photo.format == "JPEG" and photo.width == 960
    photo.verify()
    assert len(card.text.encode("utf-16-le")) <= 2048
    buttons = card.keyboard.inline_keyboard
    assert all(0 < len(row) <= 8 for row in buttons)
    assert sum(map(len, buttons)) <= 100
    for row in buttons:
        for b in row:
            assert not (b.url or b.web_app or b.callback_game)
            assert not b.callback_data or 0 < len(b.callback_data.encode()) <= 64


@pytest.mark.parametrize("key", GAMES)
def test_game_cards(key):
    g = GAMES[key]
    assert re.fullmatch("[a-z0-9]{1,12}", key)
    assert search(key) == [g]
    profile = {"page": "game." + key, "fav": []}
    card = ui.menu(profile, "DemoBot")
    check_screen(card)
    assert card.keyboard.inline_keyboard[0][0].switch_inline_query == key
    state = g.new()
    assert state == json.loads(json.dumps(state))
    match = {
        "id": "0" * 12,
        "game": key,
        "version": 1,
        "inline_id": "card",
        "names": ["Алиса", "Варя"],
        "state": state,
        "replay": None,
    }
    check_screen(ui.match_screen(match))
    assert g.view(state) == g.view(deepcopy(state))


@pytest.mark.parametrize("key", sorted(TRAIN))
def test_training_returns_control(key):
    g = GAMES[key]
    s = g.new()
    for _ in range(7):
        if "result" in s:
            break
        options = [
            a
            for row in g.view(s).rows
            for _, a in row
            if a not in ("input", "-", "cancel", "undo") and not a.startswith("?")
        ]
        for a in options:
            cp = deepcopy(s)
            try:
                g.play(cp, 0, a)
            except Invalid:
                continue
            s = cp
            train(g, s)
            assert "result" in s or s.get("turn", 0) == 0
            break
        else:
            pytest.fail(f"{key} has no legal move")
