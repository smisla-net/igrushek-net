"""Club artwork. Only studio assets, localized labels and aggregate counts reach these cards."""

from datetime import date
from functools import lru_cache
from io import BytesIO

from PIL import Image, ImageDraw

from app import locales as loc
from app.graphics import brand as b
from app.graphics import picture
from app.graphics.rendering import artwork
from app.locales import tr
from app.model import Game


def _tile(im, key, center, size):
    """Reuse the illustrated cover the player sees in inline search."""
    x, y = center
    with Image.open(BytesIO(picture.thumb(key))) as source:
        image = source.resize((size, size), b.AA)
    mask = Image.new("L", (size, size))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size - 1, size - 1), radius=size // 6, fill=255)
    im.paste(image, (x - size // 2, y - size // 2), mask)


def club(game: Game):
    lines = tr(("Игровой", "клуб"), ("Game", "club"), ("游戏", "俱乐部"))
    return _club(game.key, loc.title(game), lines, b.pose("victory", "spin", "toss", "playpad"))


@artwork
@lru_cache(12)
def _club(key, title, lines, art):
    im = Image.new("RGB", (b.W, b.H), b.DARK["paper"])
    b.wordmark(im, dark=True)
    b.display(im, lines, b.PAD - 2, 207, 414, 94, b.DARK["ink"], b.DARK["red"])
    b.game_icon(im, key, b.PAD + 21, 362, 42, b.DARK["red"])
    b.text(im, title, b.PAD + 58, 361, 36, b.DARK["ink"], 390, face="Bold")
    b.centre(im, b.illustration(art, 342, 339, True), 697, 224)
    return b.jpeg(im)


def daily(game: Game, day: date):
    label = tr("Игра дня", "Game of the day", "今日游戏")
    return _daily(game.key, loc.title(game), label, day)


@artwork
@lru_cache(12)
def _daily(key, title, label, day):
    im = Image.new("RGB", (b.W, b.H), b.PAPER)
    b.wordmark(im)
    b.text(im, label, b.PAD, 143, 38, b.LIGHT["red-copy"], 447, face="Bold")
    b.display(im, picture._headline(title, 447), b.PAD - 2, 246, 447, 73)
    date_stamp = f"{day:%d.%m.%Y}"
    b.text(im, date_stamp, b.PAD, 361, 37, b.INK, 414, face="Bold")
    b.underline(im, b.PAD, 386, 190)
    _tile(im, key, (718, 224), 300)
    return b.jpeg(im)


def picks(games: list[Game]):
    return _picks(tuple(game.key for game in games), tr("Для тебя", "For you", "为你推荐"))


@artwork
@lru_cache(24)
def _picks(keys, title):
    im = Image.new("RGB", (b.W, b.H), b.DARK["paper"])
    b.wordmark(im, dark=True)
    b.text(im, title, b.W - b.PAD, 72, 48, b.DARK["ink"], 430, "r")
    b.underline(im, b.W - b.PAD - 129, 109, 126, b.DARK["red"])
    d = ImageDraw.Draw(im)
    for i, key in enumerate(keys):
        x = 207 + i * 273
        _tile(im, key, (x, 260), 226)
        d.ellipse((x - 121, 139, x - 65, 195), b.ACCENT)
        b.text(im, str(i + 1), x - 93, 166, 37, b.INK, 42, "m")
    return b.jpeg(im)


@artwork
def rivals(count: int):
    title = tr("Соперники", "Rivals", "常玩伙伴")
    sub = (
        tr(f"Игроков  ·  {count}", f"Players  ·  {count}", f"共 {count} 位玩家")
        if count
        else tr("Первая встреча", "First match", "首次对局")
    )
    im = Image.new("RGB", (b.W, b.H), b.LIGHT["red"])
    b.wordmark(im, red=True)
    end = b.display(im, [title], b.PAD - 2, 201, 427, 88)
    width = min(192, end * 0.7)
    b.underline(im, b.PAD + end - width - 3, 259, width, b.INK)
    b.text(im, sub, b.PAD, 355, 36, b.INK, 441, face="Bold")
    art = b.pose("playpad", "wink", "phone", "knight")
    b.centre(im, b.illustration(art, 332, 340, True), 706, 224)
    return b.jpeg(im)
