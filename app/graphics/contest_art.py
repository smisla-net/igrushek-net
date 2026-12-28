"""Studio scoreboards. These renderers only receive public contest data."""

from io import BytesIO

from PIL import Image, ImageDraw, ImageOps

from app.catalog import GAMES
from app.graphics import brand as b
from app.graphics.field_art import paint_cell
from app.graphics.rendering import artwork
from app.locales import title, tr
from app.play.players import ALL_ANIMALS

LEFT, RIGHT = b.PAD, b.W - b.PAD


def icon(c, entrant):
    return ALL_ANIMALS[c["roster"][entrant]["animal"]][0]


def _name(c, entrant, viewer):
    player = c["roster"][entrant]
    return tr("Ты", "You", "你") if player["uid"] == viewer else player["name"]


def _line(im, top, bottom, *, color=b.LIGHT["line"]):
    ImageDraw.Draw(im).rounded_rectangle((LEFT, top, RIGHT, bottom), radius=18, fill=color)


@artwork
def live(image, c, heading, *, compact=False):
    """Append a separate scoreboard above the game so duel points stay distinct."""
    with Image.open(BytesIO(image)) as board:
        im = Image.new("RGB", (board.width, board.height + 112), b.PAPER)
        im.paste(board, (0, 112))
        y = round(board.height * 0.088) + 46
    _line(im, y - 34, y + 34, color=b.INK)
    if c["kind"] == "series":
        b.text(im, heading, LEFT + 24, y, 36, b.PAPER, b.SPAN - 348, face="Bold")
        for i, score in enumerate(c["score"]):
            x = RIGHT - 280 + i * 147
            b.paste_icon(im, icon(c, i), x, y, 48)
            b.text(im, score, x + 53, y, 43, b.PAPER, 48, "m")
        b.text(im, "·", RIGHT - 180, y - 1, 62, b.ACCENT, 44, "m")
    else:
        b.game_icon(im, "chess", LEFT + 45, y, 44, b.ACCENT)
        b.text(im, heading, LEFT + 90, y, 36, b.PAPER, b.SPAN - 110, face="Bold")
    return b.board_jpeg(im, compact=compact)


def _hero(im, c, stamp, champion, default, grid):
    b.wordmark(im, y=84)
    b.text(im, stamp, RIGHT, 84, 33, b.LIGHT["dim"], 390, "r", face="Bold")
    if champion is not None:
        b.paste_icon(im, icon(c, champion), LEFT + 51, 205, 102)
        b.text(im, default, LEFT + 126, 164, 34, b.LIGHT["red-copy"], 431, face="Bold")
        b.text(
            im,
            b.fit_name(c["roster"][champion]["name"], 431, min_size=42),
            LEFT + 126,
            229,
            63,
            b.INK,
            431,
        )
        sticker = b.pose("victory", "spin", "magic", "present")
    else:
        width = b.display(im, [default], LEFT, 198, 562, 66)
        b.underline(im, LEFT + width - 127, 251, 124)
        sticker = b.pose("flight", "playpad", "knight", "toss")
    if grid:
        # The winning line should still be visible after the final tap.
        draw = ImageDraw.Draw(im)
        for y, row in enumerate(grid):
            for x, cell in enumerate(row):
                paint_cell(im, draw, cell, RIGHT - 184 + x * 54, 124 + y * 54, 54, (x + y) % 2, False)
    else:
        b.centre(im, b.illustration(sticker, 207, 146), RIGHT - 104, 206)


@artwork
def series(c, viewer, grid=None):
    im = Image.new("RGB", (b.W, 646), b.PAPER)
    n = c["number"]
    stamp = tr(f"Партия {n}", f"Game {n}", f"第 {n} 局")
    champion = next((i for i, v in enumerate(c["score"]) if v == 3), None)
    heading = (
        tr("Победа в серии", "Series winner", "系列赛冠军")
        if champion is not None
        else tr("До трёх побед", "First to three", "先赢三局")
    )
    _hero(im, c, stamp, champion, heading, grid)
    d = ImageDraw.Draw(im)
    for entrant, score in enumerate(c["score"]):
        x = LEFT + 402 * entrant
        ahead = score > c["score"][1 - entrant]
        bg = b.INK if ahead else b.LIGHT["tint"]
        ink = b.PAPER if ahead else b.INK
        d.rounded_rectangle((x, 300, x + 390, 486), 24, fill=bg)
        b.paste_icon(im, icon(c, entrant), x + 58, 356, 70)
        name = b.fit_name(_name(c, entrant, viewer), 252, min_size=32)
        b.text(im, name, x + 112, 356, 42, ink, 252, face="Bold")
        b.text(im, score, x + 55, 434, 64, ink, 65, "m")
        for j in range(3):
            left = x + 112 + j * 84
            d.rounded_rectangle(
                (left, 425, left + 72, 445),
                10,
                fill=b.ACCENT if j < score else (b.DARK if ahead else b.LIGHT)["line"],
            )
    if champion is None:
        game = GAMES[c["next"]]
        b.game_icon(im, game.key, LEFT + 23, 551, 46, b.ACCENT)
        b.text(
            im,
            tr("Дальше", "Next", "下一局") + "  ·  " + title(game),
            LEFT + 62,
            551,
            40,
            b.INK,
            b.SPAN - 65,
            face="Bold",
        )
    else:
        b.text(
            im,
            tr("Серия завершена", "Series complete", "系列赛已结束"),
            b.W // 2,
            551,
            39,
            b.LIGHT["dim"],
            b.SPAN,
            "m",
            face="Bold",
        )
    return b.jpeg(im)


def stage(size):
    return {
        8: tr("Четвертьфинал", "Quarterfinal", "八强赛"),
        4: tr("Полуфинал", "Semifinal", "半决赛"),
        2: tr("Финал", "Final", "决赛"),
        1: tr("Кубок", "Cup", "奖杯"),
    }[size]


@artwork
def bracket(c, focus, viewer, grid=None):
    """First column shows names. Symbols follow the same player through every round."""
    tree = c["tree"]
    count = len(tree[0])
    champion = tree[-1][0]
    pitch = {8: 91, 4: 103, 2: 122}[count]
    height = 450 + count * pitch
    im = Image.new("RGB", (b.W, height), b.PAPER)
    d = ImageDraw.Draw(im)
    stamp = tr("Турнир", "Tournament", "锦标赛")
    if champion is not None:
        heading = tr("Победа в турнире", "Tournament winner", "锦标赛冠军")
    else:
        heading = tr("Сетка турнира", "The bracket", "对阵表")
    _hero(im, c, stamp, champion, heading, grid)
    # Keep quarters, semis and the final separated even on a 320px-wide phone.
    name_width = {8: 282, 4: 325, 2: 374}[count]
    middle = LEFT + name_width
    steps = len(tree) - 1
    col_width = (RIGHT - 56 - middle) / steps

    def point(level, slot):
        return (middle + round(level * col_width), 344 + round((slot + 0.5) * pitch * (2**level)))

    for level, entries in enumerate(tree):
        x = point(level, 0)[0]
        b.text(
            im,
            stage(len(entries)),
            x if level else LEFT,
            310,
            29,
            b.LIGHT["dim"],
            int(col_width) - 3 if level else name_width,
            "m" if level else "l",
            face="Bold",
        )
        if level == 0:
            continue
        # Draw links before the nodes to keep ends hidden underneath.
        for i, winner in enumerate(entries):
            x0, y0 = point(level - 1, 2 * i)
            _, y1 = point(level - 1, 2 * i + 1)
            _, y = point(level, i)
            bend = (x0 + x) // 2
            shade = b.ACCENT if winner is not None else b.LIGHT["line"]
            d.line([(bend, y), (x, y)], fill=shade, width=6)
            for j, source_y in enumerate((y0, y1)):
                entrant = tree[level - 1][2 * i + j]
                if level == 1 and entrant is None:
                    continue
                highlighted = winner is not None and winner == entrant
                d.line(
                    [(x0, source_y), (bend, source_y), (bend, y)],
                    fill=b.ACCENT if highlighted else b.LIGHT["line"],
                    width=6,
                )
    for level, entries in enumerate(tree):
        for i, entrant in enumerate(entries):
            x, y = point(level, i)
            selected = entrant is not None and entrant in focus
            bg = b.INK if selected else b.LIGHT["tint"]
            ink = b.PAPER if selected else b.INK
            if level == 0:
                if entrant is None:
                    b.text(
                        im,
                        tr("Без соперника", "Bye", "轮空"),
                        LEFT + 18,
                        y,
                        29,
                        b.LIGHT["dim"],
                        name_width - 18,
                        face="Text",
                    )
                    continue
                d.rounded_rectangle((LEFT, y - 36, x, y + 36), 21, fill=bg)
                b.paste_icon(im, icon(c, entrant), LEFT + 40, y, 52)
                name = b.fit_name(_name(c, entrant, viewer), name_width - 88, min_size=27)
                b.text(im, name, LEFT + 78, y, 34, ink, name_width - 88, face="Bold")
            elif entrant is not None:
                r = 49 if len(entries) == 1 else 38
                d.ellipse((x - r, y - r, x + r, y + r), fill=b.ACCENT if len(entries) == 1 else bg)
                b.paste_icon(im, icon(c, entrant), x, y, round(1.35 * r))
            else:
                r = 24
                d.ellipse((x - r, y - r, x + r, y + r), fill=b.PAPER, outline=b.LIGHT["line"], width=4)
    # The same logo starts 61 px from the top on every bracket. Tall trees
    # need more paper above the entire composition for Telegram's 8% crop.
    if count >= 4:
        im = ImageOps.expand(im, (0, 40 if count == 8 else 12, 0, 0), fill=b.PAPER)
    return b.jpeg(im)
