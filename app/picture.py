"""JPEG renderer. A private view is rendered separately for a direct Telegram upload."""

import math
from functools import lru_cache
from io import BytesIO
from pathlib import Path

import emoji
from PIL import Image, ImageColor, ImageDraw, ImageFont, ImageOps

from app.model import View

W = 960
BRIGHT = "#ffffff"
PALE = "#d5d9ff"
MINT = "#54f5db"
GOLD = "#ffcf50"
CORAL = "#ff9568"
THEMES = {"board": "#4026a5", "duel": "#832457", "coop": "#006c79", "word": "#284997", "solo": "#54409b"}
CATS = {"board": "На доске", "duel": "Дуэли", "coop": "Вместе", "word": "Слова", "solo": "Головоломки"}
FONTS = Path("/usr/share/fonts/truetype")
DUO = Path(__file__).parent / "art/duo.png"


@lru_cache(160)
def font(size, face="Black"):
    if face == "Emoji":
        return ImageFont.truetype(str(FONTS / "noto/NotoColorEmoji.ttf"), 109)
    if face == "Symbols":
        return ImageFont.truetype(str(FONTS / "dejavu/DejaVuSans.ttf"), size)
    return ImageFont.truetype(str(FONTS / f"lato/Lato-{face}.ttf"), size)


def _mark(symbol: str, size: int) -> Image.Image:
    """Draw a rounded playing piece in the corresponding player's accent."""
    edge = size * 3
    src = Image.new("RGBA", (edge, edge))
    draw = ImageDraw.Draw(src)
    layers = ("#167d86", MINT) if symbol == "❌" else ("#b24235", CORAL)
    for dy, color in ((edge // 19, layers[0]), (0, layers[1])):
        width = max(2, round(edge * 0.174))
        if symbol == "⭕":
            m = edge // 25
            draw.ellipse((m, dy, edge - m, edge - 2 * m + dy), outline=color, width=width)
        else:
            radius = width // 2
            lo, hi = int(edge * 0.176), int(edge * 0.824)
            for a, b in ((lo, hi), (hi, lo)):
                y0, y1 = lo - edge // 31 + dy, hi - edge // 31 + dy
                draw.line((a, y0, b, y1), fill=color, width=width)
                for x, y in ((a, y0), (b, y1)):
                    draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=color)
    return src.resize((size, size), Image.Resampling.LANCZOS)


@lru_cache(160)
def sticker(s, size):
    if s in ("❌", "⭕"):
        return _mark(s, size)
    src = Image.new("RGBA", (152, 142))
    ImageDraw.Draw(src).text((76, 70), s, font=font(109, "Emoji"), anchor="mm", embedded_color=True)
    box = src.getbbox()
    if box:
        src = src.crop(box)
    src.thumbnail((size, size), Image.Resampling.LANCZOS)
    return src


def paste_icon(im, s, x, y, size):
    pic = sticker(s, int(size))
    im.paste(pic, (int(x - pic.width / 2), int(y - pic.height / 2)), pic)


def text(im, s, x, y, size, fill=BRIGHT, width=W - 64, align="l", face="Black"):
    s = str(s).replace("\n", " ").strip()[:125]
    if not s:
        return
    runs = []

    def normal(part):
        if part:
            sym = any(ord(c) > 0x21FF and c not in "…—" for c in part)
            runs.append((part, "Symbols" if sym else face))

    pos = 0
    for e in emoji.emoji_list(s):
        normal(s[pos : e["match_start"]])
        runs.append((e["emoji"], "Emoji"))
        pos = e["match_end"]
    normal(s[pos:])

    def advance(run):
        return size * 1.08 if run[1] == "Emoji" else font(size, run[1]).getlength(run[0])

    length = sum(map(advance, runs))
    if length > width:
        size = max(8, int(size * width / length))
        length = sum(map(advance, runs))
    if align == "m":
        x -= length / 2
    if align == "r":
        x -= length
    d = ImageDraw.Draw(im)
    for part, style in runs:
        if style == "Emoji":
            paste_icon(im, part, x + size * 0.54, y, size)
        else:
            d.text((round(x), round(y)), part, font=font(size, style), fill=fill, anchor="lm")
        x += advance((part, style))


@lru_cache(12)
def background(h, tint, mascot=False):
    # Work on a small radial gradient, then enlarge once per layout.
    img = Image.new("RGB", (96, h // 10))
    a = ImageColor.getrgb(tint)
    pixels = []
    for y in range(img.height):
        for x in range(96):
            k = max(0, 1 - math.hypot((x - 10) / 91, (y - 6) / max(img.height, 54))) ** 1.5
            pixels.append(tuple(round(c * (1 - k) + v * k) for c, v in zip((20, 16, 62), a)))
    img.putdata(pixels)
    im = img.resize((W, h), Image.Resampling.BICUBIC)
    d = ImageDraw.Draw(im, "RGBA")
    for x in range(22, W, 34):
        for y in range(25, h, 34):
            alpha = round(16 * max(0, min(1, (492 - x) / 75))) if mascot else 16
            if alpha:
                d.ellipse((x - 2, y - 2, x + 2, y + 2), fill=(255, 255, 255, alpha))
    return im


@lru_cache(1)
def duo():
    with Image.open(DUO) as source:
        return ImageOps.fit(source.convert("RGB"), (468, 468), method=Image.Resampling.LANCZOS)


def jpeg(im):
    dest = BytesIO()
    im.save(dest, format="JPEG", quality=91, subsampling=0)
    return dest.getvalue()


def label(im, x, y, caption, color=MINT, width=190):
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((x, y - 24, x + width, y + 24), 24, color)
    text(im, caption, x + width / 2, y, 24, "#191449", width - 26, "m")


def star(d, x, y, k, color):
    d.polygon(
        [
            (x - k, y),
            (x - k // 5, y - k // 5),
            (x, y - k),
            (x + k // 5, y - k // 5),
            (x + k, y),
            (x + k // 5, y + k // 5),
            (x, y + k),
            (x - k // 5, y + k // 5),
        ],
        fill=color,
    )


@lru_cache(92)
def cover(title, subtitle="", icon="", theme="board", tag="ИГРУШЕК.НЕТ"):
    im = background(448, THEMES.get(theme, THEMES["board"]), mascot=not icon).copy()
    d = ImageDraw.Draw(im, "RGBA")
    if not icon:
        # A vignette blends the illustrated mascots into the menu.
        alpha = Image.new("L", (468, 1))
        alpha.putdata([round(min(1, i / 42) ** 0.7 * 255) for i in range(468)])
        im.paste(duo(), (492, -10), alpha.resize((468, 468)))
        tw = 418
    else:
        for radius, alpha in ((202, 18), (167, 25), (136, 32)):
            d.ellipse(
                (748 - radius, 224 - radius, 748 + radius, 224 + radius), fill=(187, 169, 255, alpha)
            )
        paste_icon(im, icon, 748, 224, 235)
        star(d, 605, 103, 18, MINT)
        star(d, 885, 331, 23, GOLD)
        star(d, 885, 105, 12, BRIGHT)
        tw = 500
    label(im, 48, 77, tag, width=244)
    words = title.split()
    if len(words) > 1 and font(74).getlength(title) > tw:
        pos = min(
            range(1, len(words)), key=lambda i: max(len(" ".join(words[:i])), len(" ".join(words[i:])))
        )
        lines = [" ".join(words[:pos]), " ".join(words[pos:])]
    else:
        lines = [title]
    for i, line in enumerate(lines):
        text(im, line, 47, 214 + (i - (len(lines) - 1) / 2) * 84, 78, BRIGHT if not i else GOLD, tw)
    text(im, subtitle, 49, 363, 34, PALE, tw, face="Bold")
    return jpeg(im)


@lru_cache(80)
def thumb(icon):
    im = background(448, THEMES["board"]).crop((0, 0, 448, 448))
    paste_icon(im, icon, 224, 224, 130)
    return jpeg(im.resize((160, 160), Image.Resampling.LANCZOS))


def paint_cell(im, d, token, x, y, k, light, theme):
    shade = (
        ("#544898" if light else "#392c77") if theme == "board" else ("#36547c" if light else "#223f69")
    )
    special = {
        "🟩": "#139974",
        "🟦": "#2e77cb",
        "🟧": "#df7617",
        "⬛": "#232440",
        "🟨": "#b87e12",
        "⬜": "#50517e",
    }
    token = str(token).strip()
    if token in special:
        shade = special[token]
        token = ""
    elif len(token) > 1 and token[0] in special:
        shade = special[token[0]]
        token = token[1:]
    r = max(5, min(k // 6, 21))
    d.rounded_rectangle((x + 2, y + 3, x + k - 3, y + k - 2), r, "#130e3a")
    d.rounded_rectangle((x + 2, y + 1, x + k - 3, y + k - 5), r, shade)
    cx, cy = x + k / 2, y + k / 2 - 2
    if token and token[0] in "♔♕♖♗♘♙♚♛♜♝♞♟":
        u = ord(token[0]) - ord("♔")
        d.text(
            (cx, cy),
            chr(ord("♚") + u % 6),
            font=font(int(k * 0.86), "Symbols"),
            anchor="mm",
            fill="#fff7dc" if u < 6 else "#100c26",
            stroke_width=1,
            stroke_fill="#ddd4ff" if u >= 6 else "#150d30",
        )
    elif emoji.is_emoji(token):
        paste_icon(im, token, cx, cy, k * 0.68)
    elif token:
        text(
            im,
            token,
            cx,
            cy,
            min(112, int(k * 0.62)),
            GOLD if token in ("①", "②", "•") else BRIGHT,
            k * 0.86,
            "m",
        )


def board(
    title, theme, icon, names, view: View, version, result=None, turn=None, *, private=False, ready=()
):
    grid = view.grid
    lines = [s for s in view.lines if s][:4]
    pair = lines[:2] if icon == "🌊" and len(lines) >= 3 else None
    if pair:
        lines = lines[2:]
    rows = len(grid)
    cols = max((len(row) for row in grid), default=0)
    k = min(206, 764 // max(1, cols), 724 // max(1, rows))
    if rows < 3:
        k = min(k, 145)
    top = 246 if view.coords and cols else 207
    region = rows * k if cols else 200
    h = top + region + 47 * len(lines) + 54
    im = background(h, THEMES.get(theme, THEMES["board"])).copy()
    d = ImageDraw.Draw(im)
    paste_icon(im, icon, 69, 63, 68)
    text(im, title, 121, 63, 53, width=558)
    tag = "ФИНАЛ" if result is not None else f"ШАГ  {version + 1:02}"
    if private:
        tag = "ЛИЧНОЕ"
    label(im, W - 230, 64, tag, GOLD if result is not None else MINT, 190)
    for i, name in enumerate(names):
        left = 38 + 450 * i
        color = [MINT, CORAL][i]
        highlight = turn == i if result is None else result in (i, 3)
        d.rounded_rectangle(
            (left, 119, left + 434, 180),
            17,
            fill="#1c194c",
            outline=color if highlight else "#645593",
            width=3 if highlight else 1,
        )
        text(im, str(i + 1), left + 30, 149, 31, color, 50, "m")
        confirmed = result is None and i < len(ready) and ready[i]
        text(im, name, left + 67, 149, 33, BRIGHT, 295 if confirmed else 345)
        if confirmed:
            paste_icon(im, "✅", left + 396, 149, 31)
    if cols:
        x0 = (W - cols * k) // 2
        if view.coords:
            chess = view.coords == "chess"
            alphabet = "abcdefgh" if chess else "АБВГДЕЖЗ"
            for ci, letter in enumerate(alphabet[:cols]):
                text(im, letter, x0 + (ci + 0.5) * k, top - 32, 33, PALE, k, "m")
            for ri in range(rows):
                number = rows - ri if chess else ri + 1
                text(im, number, x0 - 32, top + (ri + 0.5) * k - 2, 33, PALE, 50, "m")
        for ri, row in enumerate(grid):
            for ci, tok in enumerate(row):
                paint_cell(im, d, tok, x0 + ci * k, top + ri * k, k, (ri + ci) % 2, theme)
    elif pair:
        for i, word in enumerate(pair):
            left = 38 + i * 476
            color = [MINT, GOLD][i]
            d.rounded_rectangle(
                (left, top + 16, left + 407, top + 174), 28, fill="#201b53", outline=color, width=3
            )
            text(im, word, left + 204, top + 93, 50, color, 362, "m")
        paste_icon(im, "🌊", 480, top + 94, 54)
    else:
        for i in range(3):
            x = 480 + 190 * (i - 1)
            if i == 1:
                paste_icon(im, icon if result is None else "🏆", x, top + 95, 156)
            elif len(names) > 1:
                star(d, x, top + 95, 27, MINT if not i else GOLD)
    for i, s in enumerate(lines):
        text(
            im, s, 480, top + region + 40 + 47 * i, 35, BRIGHT if i == 0 else PALE, 868, "m", face="Bold"
        )
    return jpeg(im)
