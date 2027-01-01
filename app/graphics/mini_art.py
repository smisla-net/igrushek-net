"""Mini boards. Draw from public projections only, never a match or a private chart."""

from dataclasses import dataclass
from math import atan2, degrees

from PIL import Image, ImageDraw

from app.graphics import picture
from app.graphics.brand import (
    ACCENT,
    INK,
    LIGHT,
    PAD,
    PAPER,
    SPAN,
    W,
    centre,
    fit_name,
    font,
    game_icon,
    jpeg,
    mark,
    paste_icon,
    text,
)
from app.graphics.field_art import SIGNALS
from app.graphics.rendering import artwork
from app.locales import language, msg
from app.model import View

_TOP = 184


@dataclass(frozen=True, slots=True)
class Seats:
    names: tuple[str, str]
    icons: tuple[str, str]
    turn: int | None
    result: int | None
    ready: tuple[bool, ...] = ()


def _canvas(seats, height):
    im = Image.new("RGB", (W, _TOP + height + 110), PAPER)
    picture._players(im, seats.names, 55, seats.turn, seats.result, seats.ready, seats.icons, None, False)
    picture._signature(im, _TOP + height + 37, msg("mini.photo.brand"))
    return im


def strip(game, title, brand):
    """A centre-safe 6:1 header. The game is the headline in every language."""
    im = Image.new("RGB", (W, 160), PAPER)
    game_icon(im, game, 180, 80, 72, INK)
    # Keep the wording from the catalogue, breaking long titles only between words.
    single_size = {
        ("ru", "boxes"): 44,
        ("en", "tttfour"): 48,
        ("en", "tttfive"): 48,
    }.get((language(), game))
    if single_size:
        text(im, title, 232, 78, single_size, INK, 410)
    elif " " in title and font(50).getlength(title) > 410:
        # A subtitle splits at the middle dot. Avoid dangling a conjunction.
        if " · " in title:
            first, second = title.split(" · ", 1)
        elif language() == "ru" and game == "fake":
            first, second = title.split(" ", 1)
        else:
            choices = [(title[:i], title[i + 1 :]) for i, c in enumerate(title) if c == " "]
            first, second = min(choices, key=lambda lines: max(map(font(50).getlength, lines)))
        size = 44 if max(map(font(48).getlength, (first, second))) > 410 else 48
        text(im, first, 232, 51, size, INK, 410)
        text(im, second, 232, 102, size, INK, 410)
    else:
        text(im, title, 232, 78, 56 if title[0] >= "\u3400" else 60, INK, 410)
    centre(im, mark(52), 738, 56)
    text(im, brand, 738, 108, 26, LIGHT["dim"], 153, "m", face="Bold")
    return jpeg(im, optimize=True)


@artwork
def marks(seats, grid):
    """The same public marks and winning/expiring highlights as the playable tiles."""
    im = Image.new("RGB", (W, 336), PAPER)
    d = ImageDraw.Draw(im)
    n = len(grid)
    size = 240 // n
    picture._grid(im, View("", grid=grid), size, n, 144 - size * n // 2)
    for i, (x, symbol) in enumerate(((206, "❌"), (754, "⭕"))):
        active = (seats.turn if seats.result is None else seats.result) == i
        d.rounded_rectangle((x - 124, 24, x + 124, 264), 24, INK if active else LIGHT["tint"])
        paste_icon(im, seats.icons[i], x - 47, 86, 74)
        # Keep the black cross readable even when its player's card is dark.
        d.rounded_rectangle((x + 6, 44, x + 90, 128), 18, PAPER)
        paste_icon(im, symbol, x + 48, 86, 54)
        text(
            im, fit_name(seats.names[i], 222), x, 168, 38, PAPER if active else INK, 222, "m", face="Bold"
        )
        role = picture._role(i, seats.turn, seats.result, (), None, False)
        if active:
            d.ellipse((x - 107, 215, x - 93, 229), fill=ACCENT)
        text(
            im,
            role,
            x + 12 if active else x,
            222,
            30,
            PAPER if active else LIGHT["dim"],
            188 if active else 218,
            "m",
            face="Bold",
        )
    picture._signature(im, 302, msg("mini.photo.brand"))
    return jpeg(im, optimize=True)


def _hulls(im, x, afloat):
    d = ImageDraw.Draw(im)
    for index in range(3):
        cx = x + 88 * (index - 1)
        sunk = index >= afloat
        game_icon(im, "ferry", cx, 202, 76, LIGHT["line"] if sunk else INK)
        if sunk:
            d.line((cx - 30, 232, cx + 30, 172), fill=LIGHT["red-copy"], width=6)


@artwork
def status(seats, key, values, caption):
    """A short scorecard above a playable board. Inputs are public values only."""
    height = 336 if values or caption else 196
    im = Image.new("RGB", (W, height), PAPER)
    picture._players(im, seats.names, 28, seats.turn, seats.result, seats.ready, seats.icons, None, False)
    picture._signature(im, height - 34, msg("mini.photo.brand"))
    centres = (278, 682)
    if key == "fleet":
        for x, afloat in zip(centres, values, strict=True):
            _hulls(im, x, afloat)
    elif key == "cipher":
        # The current guess and the last *own* result. Both logs stay in the disclosure.
        draft, previous = values
        paste_icon(im, seats.icons[seats.turn], 135, 188, 53)
        text(im, draft, 310, 188, 60, INK, 284, "m")
        text(im, caption, centres[0], 244, 32, LIGHT["dim"], 374, "m", face="Bold")
        if previous:
            guess, exact, moved = previous
            paste_icon(im, seats.icons[seats.turn], 508, 188, 53)
            text(im, guess, 606, 188, 56, INK, 125, "m")
            d = ImageDraw.Draw(im)
            for x, value, fill in ((714, exact, SIGNALS["🟩"]), (798, moved, SIGNALS["🟦"])):
                d.rounded_rectangle((x - 37, 153, x + 37, 223), 14, fill)
                text(im, value, x, 187, 48, INK, 64, "m")
            text(im, msg("mini.photo.review"), centres[1], 244, 32, LIGHT["dim"], 380, "m", face="Bold")
        else:
            text(im, "1  2  3  4  5  6", centres[1], 188, 47, INK, 360, "m")
            text(
                im, msg("mini.photo.different"), centres[1], 244, 32, LIGHT["dim"], 380, "m", face="Bold"
            )
    elif values:
        for x, value in zip(centres, values, strict=True):
            text(im, value, x, 186 if caption else 202, 56 if key == "wave" else 68, INK, 380, "m")
        if caption:
            text(im, caption, W // 2, 246, 34, LIGHT["dim"], SPAN, "m", face="Bold")
    elif caption:
        game_icon(im, key, PAD + 54, 202, 76, INK)
        text(im, caption, W // 2 + 48, 202, 52, INK, SPAN - 122, "m")
    return jpeg(im, optimize=True)


@artwork
def square(seats, grid, coords):
    im = _canvas(seats, 45 + 784 // len(grid) * len(grid))
    picture._grid(im, View("", grid=grid, coords=coords), 784 // len(grid), len(grid), _TOP + 45)
    return jpeg(im, optimize=True)


@artwork
def cipher(seats, attempts, draft):
    """Compare numbers top to bottom. At the end show both complete logs side by side."""
    done = seats.result is not None
    logs = [[a for a in attempts if a[0] == p] for p in range(2)]
    columns = logs if done else [logs[seats.turn]]
    count = max(map(len, columns))
    height = (0 if done else 138) + (61 + 78 * count if count else 110)
    im = _canvas(seats, height)
    d = ImageDraw.Draw(im)
    y = _TOP
    if not done:
        # Reuse the draft and initial tutorial from the classic board.
        row = [seats.icons[seats.turn], *draft.ljust(3), "│", "·", "·"]
        picture._cipher(im, [row], y, False, draft_only=bool(count))
        y += 138
    elif not count:
        picture._cipher(im, [], y, True)
    if done and count:
        # One full-width legend. Keep the wording identical to the live view
        # and leave enough room for both languages with long headings.
        for x, key, colour in [
            (PAD + 4, "ui.guess", LIGHT["tint"]),
            (PAD + 239, "ui.exact_2", SIGNALS["🟩"]),
            (PAD + 503, "ui.misplaced", SIGNALS["🟦"]),
        ]:
            d.rounded_rectangle((x, y + 9, x + 37, y + 46), 8, colour)
            text(
                im,
                msg(key),
                x + 51,
                y + 27,
                34,
                LIGHT["dim"],
                181 if key == "ui.guess" else 238,
                face="Bold",
            )
    if count:
        for index, items in enumerate(columns):
            x = PAD + index * 404
            if done:
                columns_x = (x + 89, x + 235, x + 340)
                widths = (170, 108, 88)
                if not items:
                    text(im, "—", x + 193, y + 96, 42, LIGHT["dim"], 120, "m")
            else:
                columns_x = (x + 135, x + 408, x + 663)
                widths = (268, 242, 248)
                labels = (msg("ui.guess"), msg("ui.exact_2"), msg("ui.misplaced"))
                for at, label, width in zip(columns_x, labels, widths, strict=True):
                    text(im, label, at, y + 27, 34, LIGHT["dim"], width - 2, "m", face="Bold")
            for n, (_, guess, exact, moved) in enumerate(items):
                cy = y + 96 + n * 78
                for i, (at, value, width) in enumerate(
                    zip(columns_x, (guess, exact, moved), widths, strict=True)
                ):
                    fill = (LIGHT["tint"], SIGNALS["🟩"], SIGNALS["🟦"])[i]
                    cell = (at - width // 2, cy - 35, at + width // 2, cy + 35)
                    winner = done and i == 0 and exact == 3
                    d.rounded_rectangle(cell, 13, fill, outline=INK if winner else None, width=6)
                    text(im, value, at, cy - 1, 46, INK, width - 8, "m")
    return jpeg(im, optimize=True)


@artwork
def fleet(seats, grid, coords, shooter):
    """The map is the shooter's log. A final slide still hides unhit hulls."""
    title = msg("mini.photo.shots", seats.icons[shooter], seats.icons[1 - shooter])
    if seats.result is not None:
        # Web K crops slides with object-fit: cover and caps them at 358px.
        # Keep both axes inside the central 510px and clear the pager below.
        im = Image.new("RGB", (W, 704), PAPER)
        text(im, title, W // 2, 40, 38, INK, 510, "m", face="Bold")
        picture._grid(im, View("", grid=grid, coords=coords), 76, 6, 124)
        text(im, msg("mini.photo.brand"), W // 2, 612, 28, LIGHT["dim"], 446, "m", face="Bold")
        return jpeg(im, optimize=True)

    im = _canvas(seats, 102 + 6 * 126)
    text(im, title, W // 2, _TOP + 22, 39, INK, SPAN, "m", face="Bold")
    picture._grid(im, View("", grid=grid, coords=coords), 126, 6, _TOP + 102)
    return jpeg(im, optimize=True)


@artwork
def radio(seats, grid, coords, route, course):
    """A continuous track for actual travel, a dashed arrow for a proposal."""
    step, y = 126, _TOP + 45
    im = _canvas(seats, 45 + 6 * step)
    # Draw the route before placing the boat, port and hazards on top.
    blank = [["" for _ in row] for row in grid]
    picture._grid(im, View("", grid=blank, coords=coords), step, 6, y)
    d = ImageDraw.Draw(im)

    def point(cell):
        return W // 2 + 20 - 3 * step + step // 2 + cell % 6 * step, y + step // 2 + cell // 6 * step

    points = list(map(point, route))
    if len(points) > 1:
        d.line(points, fill=LIGHT["dim"], width=10, joint="curve")
    for px, py in points[:-1]:
        d.ellipse((px - 11, py - 11, px + 11, py + 11), fill=LIGHT["dim"])
    if course is not None:
        sx, sy = points[-1]
        ex, ey = point(course)
        dx, dy = (ex - sx) // step, (ey - sy) // step

        def offset(dist, lateral=0):
            return sx + dist * dx - dy * lateral, sy + dist * dy + dx * lateral

        d.rounded_rectangle((ex - 58, ey - 58, ex + 58, ey + 58), 20, SIGNALS["🟦"])
        for start in (48, 72, 96):
            d.line((offset(start), offset(start + 14)), fill=INK, width=10)
        d.polygon([offset(102, -22), offset(146), offset(102, 22)], fill=INK)
    for pos, cell in enumerate(c for row in grid for c in row):
        if cell in ("🚤", "💥", "⚓", "💣"):
            paste_icon(im, cell, *point(pos), 100 if cell in ("🚤", "💥") else 72)
    return jpeg(im, optimize=True)


@artwork
def four(seats, grid):
    """Six ranks, seven files. Labels are centred above their matching controls."""
    step = SPAN // 7
    y = _TOP + 8
    im = _canvas(seats, 6 * step + 74)
    picture._grid(im, View("", grid=grid), step, 7, y)
    d = ImageDraw.Draw(im)
    x = (W - 7 * step) // 2 + step // 2
    for col in range(7):
        text(im, col + 1, x + col * step, y + 6 * step + 31, 43, INK, 80, "m")
    wins = {(r, c) for r, row in enumerate(grid) for c, cell in enumerate(row) if cell.startswith("🟩")}
    for dr, dc in ((1, 0), (0, 1), (1, 1), (1, -1)):
        for row, col in wins:
            if (row - dr, col - dc) in wins:
                continue
            n = 1
            while (row + n * dr, col + n * dc) in wins:
                n += 1
            if n >= 4:
                # A single capsule per winning line, including diagonals.

                start = x + col * step, y + row * step + step // 2
                end = start[0] + dc * (n - 1) * step, start[1] + dr * (n - 1) * step
                angle = degrees(atan2(dr, dc))
                radius = 48
                for px, py in (start, end):
                    outer = angle + (90 if (px, py) == start else -90)
                    d.arc(
                        (px - radius, py - radius, px + radius, py + radius), outer, outer + 180, INK, 6
                    )
                for sign in (-1, 1):
                    scale = sign * (radius - 2) / (dr * dr + dc * dc) ** 0.5
                    d.line(
                        [(round(px - dr * scale), round(py + dc * scale)) for px, py in (start, end)],
                        INK,
                        6,
                    )
    return jpeg(im, optimize=True)


@artwork
def wave(seats, pair, past):
    # Only the seed and jointly revealed pairs reach this function. Even a
    # 20-letter answer must fit without a hard crop or a tiny half-line.
    stacked = max(map(len, pair)) > 10
    pair_height = 220 if stacked else 156
    im = _canvas(seats, pair_height + len(past) * 66 + 22)
    d = ImageDraw.Draw(im)
    if stacked:
        for i, word in enumerate(pair):
            y = _TOP + i * 114
            d.rounded_rectangle((PAD, y, W - PAD, y + 102), 21, INK if i else LIGHT["red"])
            text(im, word, W // 2, y + 50, 51, PAPER if i else INK, SPAN - 40, "m")
    else:
        picture._words(im, pair, _TOP)
    for i, words in enumerate(reversed(past)):
        y = _TOP + pair_height + 53 + 66 * i
        text(im, words[0], 264, y, 37, LIGHT["dim"], 354, "m", face="Bold")
        d.ellipse((473, y - 7, 487, y + 7), fill=LIGHT["line"])
        text(im, words[1], 696, y, 37, LIGHT["dim"], 354, "m", face="Bold")
    return jpeg(im, optimize=True)


@artwork
def gestures(seats, scores, last, rounds):
    im = _canvas(seats, 218)
    d = ImageDraw.Draw(im)
    for x, symbol in zip((192, W - 192), last or ("?", "?"), strict=True):
        d.rounded_rectangle((x - 98, _TOP, x + 98, _TOP + 192), 29, LIGHT["tint"])
        if symbol == "?":
            text(im, symbol, x, _TOP + 94, 115, LIGHT["dim"], 150, "m")
        else:
            paste_icon(im, symbol, x, _TOP + 96, 148)
    text(im, f"{scores[0]} : {scores[1]}", W // 2, _TOP + 72, 102, INK, 315, "m")
    label = msg("mini.photo.last_round", rounds) if rounds else msg("mini.photo.goal")
    text(im, label, W // 2, _TOP + 157, 35, LIGHT["dim"], 325, "m", face="Bold")
    return jpeg(im, optimize=True)
