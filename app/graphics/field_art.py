"""Public View tokens only. Preserve colours that carry game semantics."""

import emoji

from app.graphics.brand import ACCENT, INK, LIGHT, PAPER, PRINT, font, paste_icon, text

# The same colours are named in rules or used on Telegram's native keyboard.
SIGNALS = {
    "🟩": "#95d6ac",
    "🟦": "#73afea",
    "🟧": "#fda258",
    "🟨": "#ffcb66",
    "⬛": LIGHT["line"],
    "⬜": LIGHT["tint"],
}


def _pipe(im, d, token, x, y, k, wet):
    """Draw connected ports right up to the tile boundaries, including both ends."""
    cx, cy = x + k // 2, y + k // 2
    shape = token[-1]
    radius = max(4, k // 12)
    color = "#10375b" if wet else LIGHT["dim"]
    for shapes, end in (
        ("↑┃┗┛", (cx, y)),
        ("→━┗┏", (x + k - 1, cy)),
        ("↓┃┏┓", (cx, y + k - 1)),
        ("←━┓┛", (x, cy)),
    ):
        if shape in shapes:
            d.line(((cx, cy), end), fill=color, width=radius * 2 + 1)
    d.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=color)
    if token[0] in ("💧", "🌱"):
        r = int(k * 0.33)
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=PAPER, outline=color, width=max(2, k // 35))
        paste_icon(im, token[0], cx, cy, k * 0.48)


def paint_cell(im, d, token, x, y, k, even, chess, *, pipes=False):
    token = str(token).strip()
    if chess:
        shade = LIGHT["dim"] if even else LIGHT["line"]
    else:
        shade = "#e7e4dc" if even else LIGHT["tint"]
    if token[:1] in SIGNALS:
        shade = SIGNALS[token[0]]
        token = token[1:]
    if token in ("☠", "☠️"):
        shade = LIGHT["dim"]
    r = max(7, min(k // 7, 24))
    d.rounded_rectangle((x + 3, y + 3, x + k - 4, y + k - 4), r, shade)
    if not token:
        return
    if pipes:
        _pipe(im, d, token, x, y, k, shade == SIGNALS["🟦"])
        return
    cx, cy = x + k / 2, y + k / 2
    color = PAPER if shade == LIGHT["dim"] else INK
    if token[0] in "♔♕♖♗♘♙♚♛♜♝♞♟":
        u = ord(token[0]) - ord("♔")
        d.text(
            (cx, cy),
            chr(ord("♚") + u % 6),
            font=font(int(k * 0.87), "Symbols"),
            anchor="mm",
            fill=PRINT["paper"] if u < 6 else INK,
            # At phone width the outline must still separate a white pawn
            # from a light square, or a black bishop from a dark square.
            stroke_width=max(2, min(4, round(k / 27))),
            stroke_fill=PRINT["cutout"] if u >= 6 else INK,
        )
    elif token in ("⚫", "⚪"):
        radius = k * 0.34
        c, border = (PRINT["paper"], INK) if token == "⚪" else (INK, PAPER)
        d.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), c, border, 2)
        radius -= k * 0.085
        d.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), outline=border, width=2)
    elif token == "·":
        radius = max(3, k * 0.065)
        d.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=color)
    elif token == "•":
        radius = max(6, k * 0.108)
        d.ellipse(
            (cx - radius, cy - radius, cx + radius, cy + radius), fill=ACCENT if not chess else color
        )
    elif token[-1] in ("🔵", "🟠") and emoji.is_emoji(token[:-1]):
        paste_icon(im, token[:-1], cx - k * 0.05, cy - k * 0.05, k * 0.6)
        bx, by, radius = cx + k * 0.24, cy + k * 0.24, k * 0.18
        d.ellipse((bx - radius, by - radius, bx + radius, by + radius), fill=PAPER)
        paste_icon(im, token[-1], bx, by, k * 0.30)
    elif emoji.is_emoji(token):
        paste_icon(im, token, cx, cy, k * 0.66)
    else:
        text(im, token, cx, cy, min(110, int(k * 0.61)), color, k * 0.84, "m")
