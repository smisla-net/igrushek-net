"""Shared print, type and character assets for Telegram cards."""

import json
import re
from contextvars import ContextVar
from functools import lru_cache
from io import BytesIO
from pathlib import Path

import emoji
from PIL import Image, ImageDraw, ImageFont

from app.locales import msg
from app.locales.resources import lookup

ART = Path(__file__).parents[1] / "art"
FONTS = Path("/usr/share/fonts/truetype")
ROLES = json.loads((ART / "colors.json").read_text())
LIGHT, DARK, PRINT = (ROLES[key] for key in ("light", "dark", "print"))
ACCENT = ROLES["brand"]["accent"]
ICONS = tuple(json.loads((ART / "icons.json").read_text()))
PAPER, INK = LIGHT["paper"], LIGHT["ink"]
W, H = 960, 448
PAD = 84
SPAN = W - PAD * 2
AA = Image.Resampling.LANCZOS
# The caller chooses one edition per screen or match. Context travels with
# asyncio.to_thread, so concurrent renders never change one another's artwork.
VARIANT_COUNT = 4
variant: ContextVar[int] = ContextVar("banner_variant", default=0)
_SYMBOLS = re.compile(r"([^\x20-\xff\u0400-\u045f\u2010-\u2030]+)")


def jpeg(im, *, optimize=False):
    dest = BytesIO()
    im.save(dest, format="JPEG", quality=87, subsampling=1, optimize=optimize)
    return dest.getvalue()


def board_jpeg(im, *, compact=False):
    """Downsample only the finished inline board, never intermediate artwork."""
    if not compact:
        return jpeg(im)
    # Live cards are seen inside a narrow chat column. Full-size menus
    # and scoreboards keep their original export settings.
    scaled = im.reduce(3)
    height = round(im.height / 3)
    if scaled.height != height:
        scaled = scaled.crop((0, 0, scaled.width, height))
    return compact_jpeg(scaled)


def compact_jpeg(scaled):
    dest = BytesIO()
    # Optimize entropy coding only. Keep every decoded pixel unchanged.
    scaled.save(dest, format="JPEG", quality=73, subsampling=2, optimize=True)
    return dest.getvalue()


@lru_cache(160)
def font(size, face="Display"):
    if face == "Han":
        return ImageFont.truetype("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", size, index=2)
    if face == "Emoji":
        return ImageFont.truetype(str(FONTS / "noto/NotoColorEmoji.ttf"), 109)
    if face == "Symbols":
        return ImageFont.truetype(str(FONTS / "dejavu/DejaVuSans.ttf"), size)
    return ImageFont.truetype(str(ART / "inter" / f"{face}.ttf"), size)


@lru_cache(160)
def sticker(symbol, size):
    if symbol in ("❌", "⭕"):
        edge = size * 3
        src = Image.new("RGBA", (edge, edge))
        d = ImageDraw.Draw(src)
        width = round(edge * 0.18)
        if symbol == "⭕":
            d.ellipse((2, 2, edge - 3, edge - 3), outline=ACCENT, width=width)
        else:
            r = width // 2
            lo, hi = round(edge * 0.14), round(edge * 0.86)
            for a, b in ((lo, hi), (hi, lo)):
                d.line((a, lo, b, hi), fill=INK, width=width)
                for x, y in ((a, lo), (b, hi)):
                    d.ellipse((x - r, y - r, x + r, y + r), fill=INK)
        return src.resize((size, size), AA)
    # Pillow's basic layout in the slim container gives the variation selector
    # a full glyph's width, clipping half of the symbol. The font is already
    # Noto Color Emoji. Keep selectors inside joined sequences intact.
    if len(symbol) == 2 and symbol.endswith("\ufe0f"):
        symbol = symbol[0]
    src = Image.new("RGBA", (152, 142))
    ImageDraw.Draw(src).text((76, 70), symbol, font=font(109, "Emoji"), anchor="mm", embedded_color=True)
    if box := src.getbbox():
        src = src.crop(box)
    src.thumbnail((size, size), AA)
    return src


def centre(im, pic, x, y):
    im.paste(pic, (round(x - pic.width / 2), round(y - pic.height / 2)), pic)


def paste_icon(im, s, x, y, size):
    centre(im, sticker(s, int(size)), x, y)


_HAN = re.compile(r"([\u3000-\u303f\u3400-\u9fff\uff01-\uff60]+)")


def _runs(s, face):
    def letters(raw):
        for i, part in enumerate(_SYMBOLS.split(raw)):
            if part:
                if i % 2 and _HAN.search(part):
                    for j, chunk in enumerate(_HAN.split(part)):
                        if chunk:
                            yield chunk, "Han" if j % 2 else "Symbols"
                else:
                    yield part, "Symbols" if i % 2 else face

    at = 0
    for e in emoji.emoji_list(s):
        yield from letters(s[at : e["match_start"]])
        yield e["emoji"], "Emoji"
        at = e["match_end"]
    yield from letters(s[at:])


@lru_cache(2048)
def _width(c, size, face):
    return font(size, face).getlength(c)


def _measure(part, size, face, compact):
    # Restrict glyph reuse to simple scripts on small boards. Joined scripts,
    # complex emoji and CJK still go through their regular shaping engines.
    if compact and face in ("Bold", "Text"):
        return sum(_width(c, size, face) for c in part)
    return font(size, face).getlength(part)


_ROLE_LABELS = {
    lookup(language, "ui." + seat).removeprefix(" · ")
    for language in ("ru", "en", "zh")
    for seat in ("host", "guest")
}


def fit_name(name, width, face="Bold", min_size=29, *, compact=False):
    """Keep a role suffix readable when Telegram shows two copies of the same name."""
    prefix, _, role = name.rpartition(" · ")
    if prefix and role in _ROLE_LABELS:
        name, suffix = prefix, " · " + role
    else:
        suffix = ""

    def measure(s):
        return sum(
            min_size * 1.09 if style == "Emoji" else _measure(chunk, min_size, style, compact)
            for chunk, style in _runs(s, face)
        )

    if measure(name + suffix) <= width:
        return name + suffix
    # Do not cut a compound emoji in the middle.
    units = [
        unit for chunk, style in _runs(name, face) for unit in ([chunk] if style == "Emoji" else chunk)
    ]
    while len(units) > 1 and measure("".join(units) + "…" + suffix) > width:
        units.pop()
    return "".join(units).rstrip() + "…" + suffix


def text(im, s, x, y, size, fill=INK, width=SPAN, align="l", face="Display", *, compact=False):
    """Keep numeric, emoji and Cyrillic runs together when fitting a line."""
    runs = list(_runs(str(s).replace("\n", " ").strip()[:125], face))
    if not runs:
        return

    def lengths():
        return [
            size * 1.09 if style == "Emoji" else _measure(part, size, style, compact)
            for part, style in runs
        ]

    advances = lengths()
    while sum(advances) > width and size > 8:
        size = max(8, min(size - 1, int(size * width / sum(advances))))
        advances = lengths()
    x -= sum(advances) * {"l": 0, "r": 1, "m": 0.5}[align]
    d = ImageDraw.Draw(im)
    for (part, style), adv in zip(runs, advances, strict=True):
        if style == "Emoji":
            paste_icon(im, part, x + adv / 2, y, size)
        elif compact and style in ("Bold", "Text"):
            at = x
            for char in part:
                if glyph := _letter(char, size, style):
                    left, top, mask = glyph
                    im.paste(fill, (round(at) + left, round(y) + top), mask)
                at += _width(char, size, style)
        else:
            d.text((round(x), round(y)), part, font=font(size, style), anchor="lm", fill=fill)
        x += adv


@lru_cache(1024)
def _advance(c, size):
    return font(size).getlength(c) - size * 0.046


@lru_cache(1024)
def _letter(c, size, style="Display"):
    """Only raster masks of individual glyphs, never player text."""
    face = font(size, style)
    left, top, right, bottom = face.getbbox(c, anchor="lm")
    if bottom <= top or right <= left:
        return None
    mask = Image.new("L", (right - left, bottom - top))
    ImageDraw.Draw(mask).text((-left, -top), c, font=face, anchor="lm", fill=255)
    return left, top, mask


def display(im, lines, x, y, width, limit, color=INK, accent=None):
    """Studio headline with tight tracking, common size and a fixed optical centre."""

    if any(_HAN.search(line) for line in lines):
        size = min(limit, int(width / max(map(len, lines))))
        for i, line in enumerate(lines):
            text(
                im,
                line,
                x,
                y + (i - (len(lines) - 1) * 0.5) * size * 1.09,
                size,
                (accent or color) if i else color,
                width,
            )
        return len(lines[-1]) * size

    def measures(raw, size):
        return [_advance(c, size) for c in raw]

    size = limit
    while True:
        longest = max(sum(measures(line, size)) + size * 0.046 for line in lines)
        if longest <= width or size <= 10:
            break
        size = max(10, min(size - 1, int(size * width / longest)))
    # A descender above an accent (р / й in «Морской бой») needs extra space.
    leading = size * 0.96
    if len(lines) == 2:
        first, second = (font(size).getbbox(t, anchor="lm") for t in lines)
        leading = max(leading, first[3] - second[1] + size * 0.09)
    for i, line in enumerate(lines):
        dx = x
        cy = y + (i - (len(lines) - 1) * 0.5) * leading
        for c, adv in zip(line, measures(line, size), strict=True):
            if glyph := _letter(c, size):
                left, top, mask = glyph
                im.paste((accent or color) if i else color, (round(dx) + left, round(cy) + top), mask)
            dx += adv
    return dx - x


@lru_cache(24)
def mark(size):
    with Image.open(ART / "mark.png") as source:
        return source.resize((size, size), AA)


def wordmark(im, y=72, *, dark=False, red=False, credit=None):
    if not red:
        centre(im, mark(46), PAD + 23, y)
    text(
        im,
        credit or msg("play.studio"),
        PAD if red else PAD + 56,
        y,
        26,
        DARK["ink"] if dark else INK,
        315,
        face="Bold",
    )


def underline(im, x, y, w, fill=ACCENT):
    # A tapered brush stroke, like the one in identity/templates/compose.js.
    w = max(1, round(w))
    stroke = Image.new("RGBA", (w * 3, 54))
    ImageDraw.Draw(stroke).polygon(
        [
            (
                round(t * w * 3),
                round(3 * (4 + 14 * (t - 0.62) ** 2 + side * (0.9 + 2.8 * (4 * t * (1 - t)))) + 7),
            )
            for side in (-1, 1)
            for t in ([i / 60 for i in range(61)] if side < 0 else [i / 60 for i in range(60, -1, -1)])
        ],
        fill=fill,
    )
    centre(im, stroke.resize((w, 18), AA), x + w / 2, y)


def pose(first, second, third, fourth):
    return (first, second, third, fourth)[variant.get() % VARIANT_COUNT]


@lru_cache(48)
def illustration(kind, w, h, outline=False):
    files = {
        "spin": "mascot-spin.png",
        "flight": "mascot-flight.png",
        "bot": "bot.webp",
        "desk": "workbench.webp",
        "walk": "mascot.webp",
        "wink": "mascot.webp",
        "love": "mascot.webp",
    }
    path = ART / files[kind] if kind in files else ART / "poses" / f"{kind}.webp"
    with Image.open(path) as source:
        pic = source.convert("RGBA")
        pic.thumbnail((w, h), AA)
    if kind in {"wink", "love"}:
        with Image.open(ART / f"{kind}.png") as face:
            pic.alpha_composite(face.convert("RGBA").resize(pic.size, AA))
    if not outline:
        return pic
    sticker = Image.new("RGBA", (pic.width + 8, pic.height + 8))
    mask = pic.getchannel("A")
    for dx, dy in ((3, 0), (2, 2), (0, 3), (-2, 2), (-3, 0), (-2, -2), (0, -3), (2, -2)):
        sticker.paste(PRINT["cutout"], (4 + dx, 4 + dy, 4 + dx + pic.width, 4 + dy + pic.height), mask)
    sticker.alpha_composite(pic, (4, 4))
    return sticker


@lru_cache(1)
def _sheet():
    with Image.open(ART / "icons.png") as src:
        return src.getchannel("A")


def game_icon(im, key, x, y, size, fill):
    index = ICONS.index(key)
    left, top = (index % 9) * 144, (index // 9) * 144
    mask = _sheet().crop((left, top, left + 144, top + 144)).resize((size, size), AA)
    im.paste(fill, (x - size // 2, y - size // 2, x - size // 2 + size, y - size // 2 + size), mask)
