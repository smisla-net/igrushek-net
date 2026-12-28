"""Public controls must stand alone while the previous photo is still on screen."""

from copy import deepcopy

import pytest

from app import locales
from app.catalog import GAMES
from app.games.arcade import snake
from app.games.tactics import radio
from app.play import ui


def match(key):
    return {
        "id": "demo",
        "version": 3,
        "inline_id": "public",
        "users": [1, 2],
        "names": ["Alex", "Alex"],
        "game": key,
        "state": GAMES[key].new() | {"_animals": ["bear", "fox"]},
        "replay": None,
    }


def early(m):
    return ui.match_screen(m, "DemoBot", controls_only=True)


@pytest.mark.parametrize("lang", locales.LANGUAGES)
@pytest.mark.parametrize("key", GAMES)
def test_every_game_can_send_its_controls_without_drawing_a_photo(key, lang, monkeypatch):
    m = match(key)
    before = deepcopy(m)

    def no_image(*args, **kwargs):
        pytest.fail("The quick update tried to draw the banner")

    with locales.using(lang):
        page = ui.match_screen(m, "DemoBot", compact=True)
        monkeypatch.setattr(ui.picture, "board", no_image)
        first = early(m)
    assert first.image == b"" and first.text == page.text and first.keyboard == page.keyboard
    assert 1 < len(first.text.encode("utf-16-le")) <= 2048
    rows = first.keyboard.inline_keyboard
    assert sum(map(len, rows)) <= 100 and all(0 < len(row) <= 8 for row in rows)
    assert any(
        b.callback_data
        and b.callback_data.startswith("g:demo:3:")
        and not b.callback_data.split(":")[-1].startswith(("!", "?"))
        for row in rows
        for b in row
    )
    assert m == before


def test_four_shows_the_stack_and_keeps_column_shortcuts():
    m = match("four")
    for i in range(6):
        GAMES["four"].play(m["state"], i % 2, "2")
    rows = early(m).keyboard.inline_keyboard
    assert [row[1].text for row in rows[:6]] == ["🟡", "🔴"] * 3
    assert all(not row[1].callback_data for row in rows[:7])
    assert all(row[3].callback_data == "g:demo:3:4" for row in rows[:7])


def test_snake_cells_expose_only_legal_moves_and_keep_the_fruit():
    m = match("snake")
    m["state"]["apples"] = [23, 25]
    grid = early(m).keyboard.inline_keyboard[:7]
    assert len(grid) == 7 and all(len(row) == 7 for row in grid)
    assert grid[3][1].text == "🔵" and grid[3][5].text == "🟠"
    assert "🍎" in grid[3][2].text and not grid[3][4].callback_data
    legal = {
        b.callback_data.split(":")[-1]: 7 * y + x
        for y, row in enumerate(grid)
        for x, b in enumerate(row)
        if b.callback_data
    }
    assert legal == snake._options(m["state"])


def test_radio_shows_course_and_resources_but_never_either_private_map():
    m = match("radio")
    radio.play(m["state"], 0, "n")
    page = early(m)
    assert all(t in page.text for t in ("А6", "Е1", "А5", "Якорей 3", "Осталось ходов · 8"))
    other = deepcopy(m)
    other["state"].update(mines=[2, 3, 4], drift=[])
    assert early(other) == page


def test_quick_fares_and_ammo_are_public_not_sealed_bids():
    ferry = match("ferry")
    for n, space in enumerate(ferry["state"]["space"]):
        assert f"{space}×{3 - n}" in early(ferry).text
    m = match("bullets")
    GAMES["bullets"].play(m["state"], 0, "load")
    assert "🐻 0" in early(m).text
    GAMES["bullets"].play(m["state"], 1, "guard")
    assert "🐻 1" in early(m).text and "Щит недоступен" in early(m).text
