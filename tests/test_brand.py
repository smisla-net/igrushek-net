"""Telegram photos must survive losing 8% at each edge of the preview."""

from io import BytesIO

import pytest
from PIL import Image, ImageChops

from app.catalog import ALL
from app.club import stats
from app.games.tactics import fleet
from app.graphics import brand, contest_art, discovery_art, picture, reward_art
from app.locales import using
from app.play import rooms, ui


def assert_safe(raw):
    with Image.open(BytesIO(raw)) as im:
        assert im.format == "JPEG"
        # Ignore JPEG ringing around the flat edges of the card.
        backdrop = Image.new("RGB", im.size, im.getpixel((0, 0)))
        mask = ImageChops.difference(im, backdrop).convert("L").point(lambda v: 255 if v > 32 else 0)
        bounds = mask.getbbox()
        assert bounds, "blank card"
        x, y, right, bottom = bounds
        assert min(x, im.width - right) >= im.width * 0.08
        assert min(y, im.height - bottom) >= im.height * 0.08


@pytest.mark.parametrize("game", ALL, ids=lambda g: g.key)
def test_cards_survive_mobile_crop(game):
    assert_safe(ui.menu({"page": "game." + game.key, "fav": []}, "samplebot").image)
    state = game.new()
    m = {
        "id": "A" * 12,
        "game": game.key,
        "version": 0,
        "state": state,
        "names": ["Елизавета"],
        "inline_id": "sample",
        "users": [1, 2],
        "replay": None,
    }
    assert_safe(ui.match_screen(m).image)
    m["names"] = ["Александр Васильев"] * 2
    original = ui.match_screen(m)
    assert_safe(original.image)
    inline = rooms.render(m, compact=True)
    assert_safe(inline.image)
    assert len(inline.image) < len(original.image)
    assert (inline.text, inline.keyboard) == (original.text, original.keyboard)
    with Image.open(BytesIO(inline.image)) as small, Image.open(BytesIO(original.image)) as full:
        assert small.width == 320
        assert abs(small.height - full.height * small.width / full.width) <= 0.5


def test_personal_board_keeps_original_size():
    game = next(g for g in ALL if g.key == "fleet")
    m = {
        "id": "A" * 12,
        "game": game.key,
        "version": 1,
        "state": game.new(),
        "users": [1, 2],
        "names": ["Leo", "Mia"],
        "inline_id": "shared",
        "replay": None,
    }
    assert rooms.render(m, viewer=1, compact=True).image == rooms.render(m, viewer=1).image


def test_catalogue_icons_are_distinct():
    assert set(brand.ICONS) == {g.key for g in ALL}
    images = {picture.thumb(g.key) for g in ALL}
    assert len(images) == len(ALL)
    for raw in images:
        assert_safe(raw)


@pytest.mark.parametrize("lang", ["ru", "en", "zh"])
def test_menu_artwork_rotates_without_leaking_through_cache(lang):
    def draw(edition):
        token = brand.variant.set(edition)
        try:
            with using(lang):
                return [
                    ui.menu({"page": page, "fav": []}, "samplebot").image
                    for page in ("home", "game.chess", "game.radio", "game.mines", "cat.all.0", "help")
                ] + [discovery_art.club(ALL[0]), discovery_art.rivals(9)]
        finally:
            brand.variant.reset(token)

    current = brand.variant.get()
    editions = [draw(i) for i in range(brand.VARIANT_COUNT)]
    for page in zip(*editions, strict=True):
        assert len(set(page)) == brand.VARIANT_COUNT
        for image in page:
            assert_safe(image)
    assert draw(0) == editions[0]
    assert brand.variant.get() == current


def test_mascot_changes_leave_board_and_inline_thumbnail_intact():
    game = next(g for g in ALL if g.key == "ttt")
    state = game.new()
    match = {
        "id": "A" * 12,
        "game": game.key,
        "version": 1,
        "state": state,
        "names": ["Маша", "Лёша"],
        "inline_id": "shared",
        "users": [1, 2],
        "replay": None,
    }
    board = ui.match_screen(match).image
    icon = picture.thumb("party")
    for i in range(brand.VARIANT_COUNT):
        token = brand.variant.set(i)
        try:
            assert ui.match_screen(match).image == board
            assert picture.thumb("party") == icon
        finally:
            brand.variant.reset(token)


def test_tall_banners_keep_the_studio_mark_inside_mobile_crop():
    assert_safe(reward_art.achievements("Достижения", [("🐻", "Камбэк", 1, 1)] * 6))
    assert_safe(reward_art.week("Неделя", "10–16", stats.Record(7, 4), [1] * 7))
    roster = [{"name": f"Игрок {i}", "animal": "bear", "uid": i} for i in range(8)]
    for size in (2, 4, 8):
        tree = [list(range(size))]
        while len(tree[-1]) > 1:
            tree.append([None] * (len(tree[-1]) // 2))
        assert_safe(contest_art.bracket({"tree": tree, "roster": roster}, [], None))


def test_menus_private_map_and_profile():
    for page in [
        "home",
        "help",
        "fav",
        "find.рад",
        "cat.all.0",
        "cat.board.0",
        "cat.duel.0",
        "cat.word.0",
        "cat.coop.0",
    ]:
        assert_safe(ui.menu({"page": page, "fav": []}, "samplebot").image)
    for score in [stats.Record(100, 100), stats.Record(40, 0, 40), stats.Record(9632, 1234, 659)]:
        assert_safe(picture.chart("🏁 Алексей и друзья", score))
    state = fleet.new()
    for seat in range(2):
        assert_safe(ui.PrivateMap("", fleet.defense(state, seat), seat).render())


def test_names_stay_distinct_even_with_a_long_name_or_emoji():
    assert brand.fit_name("Alex · автор", 280) == "Alex · автор"
    for role in ["автор", "гость"]:
        name = "Александр Васильев · " + role
        assert brand.fit_name(name, 265).endswith("… · " + role)
    name = brand.fit_name("👨‍👩‍👧‍👧" * 8, 160)
    assert name.replace("👨‍👩‍👧‍👧", "") == "…"


def test_two_line_titles_have_air_between_ink_and_accents():
    for title in [g.title for g in ALL] + list(picture.COVERS):
        for width in (382, 427, 447):
            lines = picture._headline(title, width)
            if len(lines) == 1:
                continue
            image = Image.new("L", (500, 300))
            brand.display(image, lines, 10, 150, width, 92, 255)
            # The middle of the line box is not the baseline. Look for a clear
            # horizontal band between both lines, including Cyrillic accents.
            rows = [image.crop((0, i, image.width, i + 3)).getbbox() for i in range(138, 179)]
            assert None in rows, title


@pytest.mark.parametrize("symbol", ["☀", "☠", "✂", "⚔", "♟", "❄", "➡"])
def test_emoji_variation_selector_does_not_clip_glyph(monkeypatch, symbol):
    # Exercise the layout engine available in the production image even
    # when the machine running tests has advanced shaping installed.
    from PIL import ImageFont

    font = ImageFont.truetype(
        str(brand.FONTS / "noto/NotoColorEmoji.ttf"), 109, layout_engine=ImageFont.Layout.BASIC
    )
    monkeypatch.setattr(brand, "font", lambda *args: font)
    draw = brand.sticker.__wrapped__
    plain = draw(symbol, 112)
    assert plain.getbbox()
    assert draw(symbol + "\ufe0f", 112) == plain
