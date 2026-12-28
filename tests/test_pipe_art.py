"""The line touches the same edges on the card and on the keyboard."""

import pytest
from PIL import Image, ImageDraw

from app.games.arcade.pipes import GLYPH, PIPES
from app.graphics.brand import PAPER
from app.graphics.field_art import paint_cell


@pytest.mark.parametrize("mask", GLYPH)
def test_ports_match_the_flow(mask):
    state = PIPES.new()
    state["board"][state["source"]] = mask if mask.bit_count() == 1 else 1
    index = (
        state["source"]
        if mask.bit_count() == 1
        else next(n for n in range(16) if n not in (state["source"], state["sink"]))
    )
    state["board"][index] = mask
    view = PIPES.view(state)
    row, col = divmod(index, 4)
    token = view.grid[row][col]
    assert token.removeprefix("🟦") == view.rows[row][col][0]
    im = Image.new("RGB", (100, 100), PAPER)
    paper = im.getpixel((0, 0))
    paint_cell(im, ImageDraw.Draw(im), token, 0, 0, 100, True, False, pipes=True)
    for bit, edge in zip((1, 2, 4, 8), ((50, 0), (99, 50), (50, 99), (0, 50)), strict=True):
        assert (im.getpixel(edge) != paper) == bool(mask & bit)
