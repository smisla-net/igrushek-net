"""Smoke the actual Telegram keyboard and card pipeline without API access."""

from io import BytesIO

import pytest
from PIL import Image

from app import picture, ui
from app.games.tactics import GAMES
from app.model import View

pytestmark = pytest.mark.skipif(
    not all(
        (picture.FONTS / file).is_file()
        for file in ("noto/NotoColorEmoji.ttf", "lato/Lato-Black.ttf", "dejavu/DejaVuSans.ttf")
    ),
    reason="Bot image fonts required",
)


@pytest.mark.parametrize("game", GAMES, ids=lambda g: g.key)
def test_inline_card_and_feedback(game):
    state = game.new()
    match = {
        "game": game.key,
        "state": state,
        "version": 17,
        "names": ["Лидия <&>", "Лёша"],
        "id": "A" * 12,
        "inline_id": "inline",
        "replay": None,
    }
    screen = ui.match_screen(match)
    with Image.open(BytesIO(screen.image)) as banner:
        assert banner.width == 960 and banner.format == "JPEG"
        banner.verify()
    assert "<&>" not in screen.text
    rows = screen.keyboard.inline_keyboard
    assert all(1 <= len(row) <= 8 for row in rows)
    assert sum(map(len, rows)) <= 100
    actions = set()
    for row in rows:
        for btn in row:
            if btn.callback_data:
                assert len(btn.callback_data.encode()) <= 64
                if btn.callback_data.startswith("g:"):
                    actions.add(btn.callback_data.split(":", 3)[-1])
    assert actions >= {a for row in game.view(state).rows for _, a in row if a != "-"}
    game.play(
        state,
        0,
        next(a for row in game.view(state).rows for _, a in row if a != "-" and not a.startswith("?")),
    )
    match["version"] += 1
    assert ui.match_screen(match).image != screen.image


def test_mark_color_and_coordinate_gutters():
    for mark, expected in (("❌", picture.MINT), ("⭕", picture.CORAL)):
        color = tuple(bytes.fromhex(expected[1:]))
        assert (*color, 255) in {c for _, c in picture.sticker(mark, 96).getcolors(96 * 96)}
    layouts = []
    for coords in (None, "ru", "chess"):
        board = View("Проверка", grid=[[""] * 5] * 5, coords=coords)
        raw = picture.board("Игра", "duel", "🎯", ["А", "Б"], board, 1)
        with Image.open(BytesIO(raw)) as banner:
            layouts.append((banner.height, raw))
    assert layouts[0][0] < layouts[1][0] == layouts[2][0]
    assert layouts[1][1] != layouts[2][1]
