"""Telegram menu, results and public or private in-game card rendering."""

from functools import lru_cache

from PIL import Image, ImageDraw

from app.graphics.brand import (
    ACCENT,
    ART,
    DARK,
    ICONS,
    INK,
    LIGHT,
    PAD,
    PAPER,
    PRINT,
    SPAN,
    H,
    W,
    board_jpeg,
    centre,
    compact_jpeg,
    display,
    fit_name,
    font,
    game_icon,
    illustration,
    jpeg,
    mark,
    paste_icon,
    pose,
    text,
    underline,
    variant,
    wordmark,
)
from app.graphics.field_art import SIGNALS, paint_cell
from app.graphics.rendering import artwork
from app.locales import coordinates, msg, t
from app.locales.resources import source
from app.model import View

CATS = {
    "board": source("ui.boards_2"),
    "duel": source("ui.duels_2"),
    "coop": source("ui.co_op_3"),
    "word": source("ui.words_2"),
    "solo": source("ui.puzzles_2"),
}
# Edition is fixed at the edge of the app. Each row is a set of related
# gestures, not a random draw from all poses (e.g. no trophy for a loser).
COLLECTIONS = {
    "board": ("light", ("playpad", "inspect", "spin", "desk")),
    "duel": ("dark", ("playpad", "run", "toss", "wink")),
    "coop": ("light", ("listen", "flight", "magic", "phone")),
    "word": ("dark", ("shush", "bot", "listen", "magic")),
    "solo": ("print", ("magic", "toss", "playpad", "desk")),
}
COVERS = {
    source("ui.what_shall_we_play"): ("light", ("playpad", "toss", "run", "magic")),
    source("ui.all_games"): ("dark", ("spin", "walk", "playpad", "toss")),
    source("ui.boards_2"): ("light", ("knight", "playpad", "toss", "desk")),
    source("ui.duels_2"): COLLECTIONS["duel"],
    source("ui.co_op_3"): COLLECTIONS["coop"],
    source("ui.words_2"): COLLECTIONS["word"],
    source("ui.favorites"): ("red", ("love", "present", "heartfelt", "wink")),
    source("ui.search"): ("print", ("inspect", "desk", "magic", "bot")),
    source("ui.how_to_play"): ("light", ("shout", "desk", "ok", "listen")),
    source("ui.my_games_2"): ("dark", ("playpad", "knight", "run", "phone")),
    source("ui.my_animal"): ("light", ("heartfelt", "present", "wink", "magic")),
    source("ui.my_results"): ("dark", ("victory", "desk", "spin", "playpad")),
    source("ui.players_2"): ("light", ("phone", "walk", "listen", "bot")),
    source("ui.recent_games_3"): ("dark", ("desk", "knight", "spin", "toss")),
    source("ui.by_game_2"): ("light", ("wink", "knight", "playpad", "toss")),
}
FEATURED = {
    "radio": ("dark", ("phone", "shout", "listen", "shush")),
    "wave": ("light", ("listen", "shush", "bot", "phone")),
    "bluff": ("print", ("toss", "shush", "wink", "playpad")),
    "cipher": ("dark", ("shush", "desk", "magic", "listen")),
    "courier": ("red", ("run", "sent", "present", "flight")),
    "chess": ("print", ("knight", "desk", "playpad", "spin")),
    "fleet": ("light", ("phone", "inspect", "playpad", "shush")),
    "mines": ("print", ("inspect", "fix", "playpad", "run")),
    "dig": ("light", ("inspect", "magic", "ok", "present")),
    "pipes": ("red", ("fix", "inspect", "desk", "ok")),
    "keys": ("dark", ("shush", "inspect", "listen", "phone")),
    "clues": ("print", ("inspect", "listen", "shush", "shout")),
    "fake": ("light", ("shout", "shush", "inspect", "sent")),
    "snake": ("red", ("run", "playpad", "magic", "wink")),
}
PAPERS = ("light", "dark", "red", "print")


def _headline(title, width):
    if title == msg("ui.what_shall_we_play"):
        return [msg("ui.what_shall"), msg("ui.we_play")]
    if len(title) > 5 and all("\u3400" <= c <= "\u9fff" for c in title):
        mid = (len(title) + 1) // 2
        return [title[:mid], title[mid:]]
    if font(75).getlength(title) <= width:
        return [title]
    # Break at words (or an existing hyphen), never in the middle of a name.
    candidates = [
        (title[: i + 1].rstrip(), title[i + 1 :].lstrip()) for i, c in enumerate(title[:-1]) if c in " -"
    ]
    if not candidates:
        return [title]
    return min(candidates, key=lambda lines: max(font(70).getlength(s) for s in lines))


@artwork
def cover(title, subtitle="", icon="", theme="board", *, game_key=""):
    mode, cast = next(
        (style for key, style in COVERS.items() if t(key) == title),
        FEATURED.get(game_key, COLLECTIONS.get(theme, COLLECTIONS["duel"])),
    )
    if subtitle == msg("ui.waiting_for_a_friend"):
        mode, cast = "light", ("sent", "shout", "flight", "phone")
    elif subtitle == msg("ui.practice_4"):
        mode, cast = "dark", ("bot", "desk", "playpad", "run")
    elif icon == "🏆":
        mode, cast = "dark", ("victory", "playpad", "shout", "run")
    elif title == msg("admin.settings"):
        mode, cast = "light", ("fix", "desk", "ok", "inspect")
    offset = PAPERS.index(mode)
    mode = PAPERS[(offset + variant.get()) % len(PAPERS)]
    return _cover(title, subtitle, game_key, mode, pose(*cast), msg("play.studio"))


@lru_cache(128)
def _cover(title, subtitle, game_key, mode, art, credit):
    red, dark = mode == "red", mode == "dark"
    palette = DARK if dark else LIGHT
    paper = PRINT if mode == "print" else palette
    ink = paper["ink"]
    im = Image.new("RGB", (W, H), LIGHT["red"] if red else paper["paper"])
    wordmark(im, dark=dark, red=red, credit=credit)
    wide = art in {"spin", "flight", "desk"}
    # Keep at least 24 px between the longest title and the cutout at 960 px.
    width = 382 if wide else 427
    cx = 682 if wide else 704
    if mode == "print":
        centre(im, _halftone(), cx, H / 2)
    pic = illustration(art, 378 if wide else 334, 346, dark or red)
    centre(im, pic, cx, H / 2)
    lines = _headline(title, width)
    last = display(
        im,
        lines,
        PAD - 2,
        208,
        width,
        92 if len(lines) == 2 else 88,
        ink,
        ink if red or not dark else palette["red"],
    )
    if len(lines) == 1 or title == msg("ui.what_shall_we_play"):
        length = min(192, last * 0.72)
        underline(
            im,
            PAD + last - length - 3,
            (320 if "\u3400" <= title[0] <= "\u9fff" else 299) if len(lines) > 1 else 266,
            length,
            ink if red else palette["red"],
        )
    has_icon = game_key in ICONS
    if has_icon:
        game_icon(im, game_key, PAD + 20, 361, 42, palette["red"] if not red else ink)
    dx = 54 if has_icon else 0
    text(im, subtitle, PAD + dx, 360, 34, ink, width - dx, face="Text")
    return jpeg(im)


@lru_cache(1)
def _halftone():
    """A small field of print dots behind the character on warm paper."""
    im = Image.new("RGBA", (320, 320))
    dots = ImageDraw.Draw(im)
    for y in range(4, 320, 10):
        for x in range(4 + (y // 10 % 2) * 5, 320, 10):
            if (x - 160) ** 2 + (y - 160) ** 2 < 156**2:
                dots.ellipse((x - 1, y - 1, x + 2, y + 2), ACCENT)
    return im


@lru_cache(1)
def layout_cover():
    """All languages use the same centre-safe illustration. The caption carries the labels."""
    return (ART / "mini" / "layout.jpg").read_bytes()


MODE_THUMBS = ("daily", "series", "party", "categories")


@artwork
@lru_cache(80)
def thumb(key):
    if key in MODE_THUMBS:
        return (ART / "modes" / f"{key}.jpg").read_bytes()
    if key not in ICONS:
        raise KeyError(key)
    return (ART / "covers" / f"{key}.jpg").read_bytes()


@artwork
def chart(title, record):
    im = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(im)
    wordmark(im)
    # A player name may contain emoji, so keep the multi-script text path.
    text(im, title, PAD, 155, 56, INK, 477)
    text(im, msg("ui.games_2", record.played), PAD, 221, 34, LIGHT["dim"], 457, face="Text")
    d.line((PAD, 260, PAD + 456, 260), fill=LIGHT["line"], width=2)
    metrics = (
        (msg("ui.wins"), record.wins, ACCENT, PAD),
        (msg("ui.losses"), record.losses, INK, PAD + 152),
        (msg("ui.draws"), record.draws, LIGHT["line"], PAD + 360),
    )
    arc = (583, 78, 874, 369)
    start = -90
    for label, value, color, x in metrics:
        text(im, str(value), x, 306, 49, INK, 121)
        d.ellipse((x, 353, x + 14, 367), fill=color)
        text(im, label, x + 22, 359, 26, INK, 175, face="Text")
        if value:
            end = start + 360 * value / record.played
            d.arc(arc, start, end, fill=color, width=22)
            start = end
    centre(im, mark(46), 729, 148)
    text(im, f"{record.rate}%", 729, 218, 68, INK, 214, "m")
    text(im, msg("ui.wins_2"), 729, 277, 33, LIGHT["dim"], 168, "m", face="Bold")
    return jpeg(im)


def _role(i, turn, result, ready, viewer, private):
    if private:
        return msg("ui.your_fleet") if turn == i else msg("ui.opponent")
    if result is not None:
        if result in (3, i):
            return msg("ui.win")
        return {2: msg("ui.draw_2"), 4: msg("ui.game_over")}.get(result, msg("ui.loss"))
    if ready:
        if ready[i]:
            return msg("ui.choice_saved_2")
        if i == viewer:
            return msg("ui.your_choice")
        return msg("ui.still_choosing") if ready[1 - i] else msg("ui.choosing")
    if i != turn:
        return msg("ui.waiting")
    return msg("ui.your_turn") if i == viewer else msg("ui.playing_now")


@lru_cache(80)
def _role_tag(role, active, width):
    # Only fixed status labels. Names and player text are drawn separately.
    im = Image.new("RGB", (width, 46), INK if active else LIGHT["tint"])
    text(im, role, 0, 22, 30, PAPER if active else LIGHT["dim"], width, face="Bold" if active else "Text")
    return im


def _players(im, names, top, turn, result, ready, icons, viewer, private, *, compact=False):
    d = ImageDraw.Draw(im)
    width = (SPAN - 16) // 2
    for i, name in enumerate(names):
        x = PAD + (width + 16) * i
        active = result in (i, 3) if result is not None else (i == turn or bool(ready and not ready[i]))
        d.rounded_rectangle((x, top, x + width, top + 106), 22, INK if active else LIGHT["tint"])
        paste_icon(im, icons[i], x + 54, top + 53, 68)
        available = width - 116
        text(
            im,
            fit_name(name, available, compact=compact),
            x + 102,
            top + 31,
            37,
            PAPER if active else INK,
            available,
            face="Bold",
            compact=compact,
        )
        role = _role(i, turn, result, ready, viewer, private)
        if active:
            d.ellipse((x + 103, top + 68, x + 117, top + 82), ACCENT)
        dx = 126 if active else 102
        im.paste(_role_tag(role, active, width - dx - 12), (x + dx, top + 52))


@lru_cache(3)
def _footer(credit):
    im = Image.new("RGB", (W, 44), PAPER)
    _signature(im, 22, credit)
    return im


def _signature(im, y, credit):
    d = ImageDraw.Draw(im)
    for left, right in ((PAD, 235), (725, W - PAD)):
        d.line((left, y, right, y), fill=LIGHT["line"], width=2)
    text(im, credit, W // 2, y, 28, LIGHT["dim"], 446, "m", face="Bold")


def _cipher(im, grid, y, complete, *, draft_only=False):
    """Public guesses only. A draft has its own area, separate from the two counts."""
    d = ImageDraw.Draw(im)
    if not complete:
        draft = grid[-1]
        grid = grid[:-1]
        d.rounded_rectangle((PAD, y, W - PAD, y + 116), 22, LIGHT["tint"])
        paste_icon(im, draft[0], PAD + 56, y + 58, 54)
        text(im, msg("ui.input"), PAD + 101, y + 57, 36, INK, 105, face="Bold")
        for col, digit in enumerate(draft[1:4]):
            left = 316 + 98 * col
            d.rounded_rectangle((left, y + 15, left + 86, y + 101), 14, PAPER)
            if digit.strip():
                text(im, digit, left + 43, y + 57, 56, INK, 68, "m")
            else:
                d.line((left + 23, y + 72, left + 63, y + 72), fill=LIGHT["line"], width=5)
        n = sum(not digit.strip() for digit in draft[1:4])
        hint = {3: msg("ui.enter_3_digits"), 2: msg("ui.2_digits_left"), 1: msg("ui.1_digit_left")}[n]
        text(im, hint, 737, y + 57, 32, INK, 235, "m", face="Bold")
        y += 138
        if draft_only:
            return
    if not grid and complete:
        text(im, msg("ui.no_guesses_made"), W // 2, y + 54, 38, LIGHT["dim"], SPAN, "m", face="Bold")
        return
    if not grid:
        text(im, msg("ui.digits_1_to_6_no"), W // 2, y + 30, 38, INK, SPAN, "m", face="Bold")
        text(
            im,
            msg("ui.the_third_tap_checks_the"),
            W // 2,
            y + 80,
            33,
            LIGHT["dim"],
            SPAN,
            "m",
            face="Text",
        )
        return
    for x, width, label in (
        (144, 115, msg("ui.player")),
        (322, 198, msg("ui.guess")),
        (536, 196, msg("ui.exact_2")),
        (760, 222, msg("ui.misplaced")),
    ):
        text(im, label, x, y + 26, 32, LIGHT["dim"], width, "m", face="Bold")
    y += 58
    for row in grid:
        d.rounded_rectangle((PAD, y, 419, y + 76), 16, LIGHT["tint"])
        paste_icon(im, row[0], 144, y + 38, 49)
        text(im, " ".join(row[1:4]), 322, y + 37, 46, INK, 183, "m")
        for x, w, token in ((536, 103, row[5]), (760, 116, row[6])):
            d.rounded_rectangle((x - w, y, x + w, y + 76), 16, SIGNALS[token[0]])
            count = int(token[1:])
            unit = (msg("ui.digits"), msg("ui.digit"), msg("ui.digits_2"), msg("ui.digits_2"))[count]
            text(im, f"{count} {unit}", x, y + 37, 37, INK, w * 2 - 20, "m", face="Bold")
        y += 84


def _boxes(im, grid, k, top):
    """Draw the nine squares on one lattice. Posts cover the ends of the lines."""
    d = ImageDraw.Draw(im)
    posts = []
    for row, values in enumerate(grid):
        for col, token in enumerate(values):
            x, y = W // 2 + (col - 3) * k, top + k // 2 + row * k
            if row % 2 and col % 2:
                r = k - 14
                d.rounded_rectangle((x - r, y - r, x + r, y + r), 18, LIGHT["tint"])
                if token:
                    paste_icon(im, token, x, y, k * 1.04)
            elif token == "•":
                posts.append((x, y))
            elif token == "+":
                d.line((x - 14, y, x + 14, y), fill=LIGHT["dim"], width=6)
                d.line((x, y - 14, x, y + 14), fill=LIGHT["dim"], width=6)
            elif token == "━":
                d.line((x - k, y, x + k, y), fill=INK, width=12)
            elif token == "┃":
                d.line((x, y - k, x, y + k), fill=INK, width=12)
    for x, y in posts:
        d.ellipse((x - 14, y - 14, x + 14, y + 14), fill=ACCENT)


@lru_cache(144)
def _plain_cell(token, size, shade, chess):
    tile = Image.new("RGB", (size, size), PAPER)
    paint_cell(tile, ImageDraw.Draw(tile), token, 0, 0, size, shade, chess)
    return tile


@lru_cache(56)
def _axis(label):
    im = Image.new("RGB", (42, 42), PAPER)
    text(im, label, 21, 21, 32, LIGHT["dim"], 42, "m", face="Bold")
    return im


def _grid(im, view, k, cols, top, *, pipes=False):
    d = ImageDraw.Draw(im)
    x0 = (W - cols * k) // 2 + (20 if view.coords else 0)
    if view.coords:
        alphabet = coordinates.alphabet(view.coords)
        for i, c in enumerate(alphabet[:cols]):
            im.paste(_axis(c), (round(x0 + (i + 0.5) * k) - 21, top - 47))
        for i in range(len(view.grid)):
            number = coordinates.rank(view.coords, i, len(view.grid))
            im.paste(_axis(str(number)), (x0 - 49, round(top + (i + 0.5) * k) - 21))
    for row, values in enumerate(view.grid):
        for col, token in enumerate(values):
            if not pipes and token in ("", "·", "•", "1", "2", "3", "4", "5", "6", "7", "8"):
                tile = _plain_cell(token, k, (row + col) % 2, view.coords in ("chess", "chess_flip"))
                im.paste(tile, (x0 + col * k, top + row * k))
                continue
            paint_cell(
                im,
                d,
                token,
                x0 + col * k,
                top + row * k,
                k,
                (row + col) % 2,
                view.coords in ("chess", "chess_flip"),
                pipes=pipes,
            )


def _words(im, pair, top):
    d = ImageDraw.Draw(im)
    for i, word in enumerate(pair):
        x = PAD + 418 * i
        d.rounded_rectangle((x, top, x + 374, top + 156), 27, INK if i else LIGHT["red"])
        text(im, word, x + 187, top + 77, 50, PAPER if i else INK, 350, "m")
    d.ellipse((444, top + 42, 516, top + 114), fill=PAPER)
    centre(im, mark(57), 480, top + 78)


@lru_cache(16)
def _board_title(title, tag, attempt):
    im = Image.new("RGB", (W, 92), PAPER)
    centre(im, mark(58), PAD + 29, 42)
    display(im, [title], PAD + 74, 40, 460 if attempt else 543, 53)
    text(im, tag, W - PAD, 38, 33, INK, 245 if attempt else 155, "r", face="Bold")
    underline(im, W - PAD - 103, 66, 103)
    return im


def _board_lines(im, lines, cols, k, top, *, compact=False):
    for i, line in enumerate(lines):
        if cols == 7 and line.split() == list("1234567"):
            for col in range(7):
                text(
                    im,
                    col + 1,
                    W / 2 + (col - 3) * k,
                    top + 42 + i * 48,
                    37,
                    INK,
                    k,
                    "m",
                    face="Bold",
                )
            continue
        text(
            im,
            line,
            W // 2,
            top + 42 + i * 48,
            37 if i == 0 else 34,
            INK if i == 0 else LIGHT["dim"],
            SPAN - 6,
            "m",
            face="Bold" if i == 0 else "Text",
            compact=compact,
        )


@lru_cache(80)
def _small_axis(label):
    return _axis(label).reduce(3)


@lru_cache(384)
def _small_symbol(token, k, shade, chess):
    # Cache only individual built-in symbols, never tile coordinates, names,
    # entire hands, words or a composite board.
    return _small_tile(token, k, shade, chess)


def _small_tile(token, k, shade, chess):
    tile = Image.new("RGB", (k, k), PAPER)
    paint_cell(tile, ImageDraw.Draw(tile), token, 0, 0, k, shade, chess)
    return tile.reduce(3)


@lru_cache(24)
def _small_title(title, tag, attempt):
    return _board_title(title, tag, attempt).reduce(3)


@lru_cache(3)
def _small_footer(credit):
    return _footer(credit).reduce(3)


def _compact_grid(height, margin, leading, title_art, players, view, lines, k, cols):
    im = Image.new("RGB", (W // 3, round(height / 3)), PAPER)
    im.paste(title_art, (0, round((margin - 12) / 3)))
    seats = Image.new("RGB", (W, 108), PAPER)
    names, *details = players
    _players(seats, names, 0, *details, compact=True)
    im.paste(seats.reduce(3), (0, round((margin + 89) / 3)))
    im.paste(_small_footer(msg("play.studio")), (0, round((height - margin - 45) / 3)))
    top = margin + leading
    x0 = (W - cols * k) // 2 + (20 if view.coords else 0)
    chess = view.coords in ("chess", "chess_flip")
    if view.coords:
        alphabet = coordinates.alphabet(view.coords)
        for i, c in enumerate(alphabet[:cols]):
            im.paste(_small_axis(c), (round((x0 + (i + 0.5) * k) / 3) - 7, round((top - 47) / 3)))
        for i in range(len(view.grid)):
            number = coordinates.rank(view.coords, i, len(view.grid))
            im.paste(
                _small_axis(str(number)), (round((x0 - 49) / 3), round((top + (i + 0.5) * k) / 3) - 7)
            )
    xs = [round((x0 + col * k) / 3) for col in range(cols)]
    for row, values in enumerate(view.grid):
        y = round((top + row * k) / 3)
        for col, token in enumerate(values):
            draw = _small_symbol if token in TILE_SYMBOLS else _small_tile
            im.paste(draw(token, k, (row + col) % 2, chess), (xs[col], y))
    if lines:
        strip = Image.new("RGB", (W, 48 * len(lines) + 24), PAPER)
        _board_lines(strip, lines, cols, k, 0, compact=True)
        im.paste(strip.reduce(3), (0, round((top + len(view.grid) * k) / 3)))
    return compact_jpeg(im)


TILE_SYMBOLS = frozenset(
    (
        "",
        "·",
        "•",
        "❌",
        "⭕",
        "🟡",
        "🔴",
        "⚫",
        "⚪",
        "💥",
        "💣",
        "🌊",
        "🚢",
        "⛵",
        "🚩",
        "⚓",
        "🚤",
        *"↑→↓←",
        "☠️",
        "🟦",
        "🟩",
        "🟧",
        "🟨",
        "⬛",
        "⬜",
        *list("123456789♔♕♖♗♘♙♚♛♜♝♞♟"),
    )
)


@artwork
def board(
    title,
    theme,
    icon,
    names,
    view: View,
    version,
    result=None,
    turn=None,
    *,
    private=False,
    ready=(),
    icons=("🐻", "🦊"),
    viewer=None,
    personal=False,
    cipher=False,
    attempt=None,
    compact=False,
):
    lines = [s for s in view.lines if s][:4]
    pair = lines[:2] if icon == "🌊" and len(lines) >= 3 else None
    if pair:
        lines = lines[2:]
    rows = len(view.grid)
    cols = max((len(r) for r in view.grid), default=0)
    k = min(
        148 if rows < 3 else 216, (SPAN - (48 if view.coords else 0)) // max(cols, 1), 736 // max(rows, 1)
    )
    field_height = rows * k if cols else 156
    if cipher:
        lines = []
        draft = int(attempt is not None)
        n = rows - draft
        field_height = draft * 138 + (58 + n * 84 if n else 110)
    # Allocate the chrome *inside* an 8.5% inset, even for tall chess/fleet cards.
    leading = 222 + (44 if view.coords else 0)
    content = leading + field_height + len(lines) * 48 + (18 if lines else 0) + 68
    margin = max(52, round(content * 0.105))
    height = content + 2 * margin
    tag = (
        msg("ui.private")
        if private
        else msg("ui.final")
        if result is not None
        else msg("ui.co_op_3")
        if theme == "coop"
        else msg("ui.duel_2")
    )
    if viewer is not None and result is None:
        tag = msg("ui.private")
    if attempt:
        tag = msg("ui.guess_of_7", attempt)
    players = (names, turn, result, ready, icons, 0 if personal else viewer, private)
    # Composite regular grids directly at the output size. Keep the original
    # layout for joined strokes (pipes/boxes), code tables and illustrations.
    if compact and cols and not cipher and icon not in {"✏️", "🚰"}:
        return _compact_grid(
            height,
            margin,
            leading,
            _small_title(title, tag, bool(attempt)),
            players,
            view,
            lines,
            k,
            cols,
        )
    title_art = _board_title(title, tag, bool(attempt))

    im = Image.new("RGB", (W, height), PAPER)
    im.paste(title_art, (0, margin - 12))
    _players(im, names, margin + 89, turn, result, ready, icons, 0 if personal else viewer, private)
    im.paste(_footer(msg("play.studio")), (0, margin + content - 45))
    top = margin + leading
    if cipher:
        _cipher(im, view.grid, top, attempt is None)
    elif icon == "✏️" and cols == rows == 7:
        _boxes(im, view.grid, k, top)
    elif cols:
        _grid(im, view, k, cols, top, pipes=icon == "🚰")
    elif pair:
        _words(im, pair, top)
    else:
        art = pose("spin", "playpad", "toss", "wink")
        centre(im, illustration(art, 245, 156), W // 2, top + 78)
    _board_lines(im, lines, cols, k, top + field_height)
    return board_jpeg(im, compact=compact)
