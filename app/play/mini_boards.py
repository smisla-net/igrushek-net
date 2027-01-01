"""Compact board games. Every tap comes from the engine's public View."""

from app.delivery.emoji_delivery import user_html
from app.games.boards import draughts
from app.locales import msg
from app.play import mini_photo
from app.play.mini_page import MARK_BUTTONS, MARK_GAMES

_LINES = frozenset(("tttfour", "tttfive", "gomoku", "echo", "misere"))
DRAUGHTS = frozenset(("draughts", "giveaway", "pool"))
GAMES = _LINES | DRAUGHTS | {"chess", "boxes", "reversi"}


def guide(key):
    return msg("mini_boards.guide." + key)


def echo_tip(state, seat):
    """The shared 3×3 board has no axes. Describe the viewer's own oldest mark."""
    oldest = state["order"][seat][0]
    where = msg(f"mini_boards.cell.{oldest}")
    action = "place_now" if seat == state["turn"] else "place_later"
    return msg("mini_boards.oldest", MARK_BUTTONS[seat], where, msg("mini_boards." + action))


def _board(page, tiles, *, static=False):
    """Keep consistent spacing for compact, non-chess grids."""
    if not page.rich and not static:
        for row in tiles:
            page.keys.append(
                [
                    page.button(label, action, "primary" if action != "-" else None, literal=True)
                    for label, action in row
                ]
            )
        return

    if page.rich:

        def square(label, action):
            return page.tile(" " + label + " ", action)

        gap = " " if len(tiles) >= 7 else "   "
        page.grid(gap.join(square(*cell) for cell in row) for row in tiles)
    else:
        gap = " " if len(tiles) >= 7 else "  "
        page.line(*(user_html(gap.join(label for label, _ in row)) for row in tiles), gap=True)


def _finish(page, view, state):
    # The header already identifies the winner or the player who resigned.
    if "_retired" not in state:
        page.line(user_html(view.status), gap=True)


def _lines(page, view, state, done):
    small = page.key in MARK_GAMES
    seat = state["turn"]
    marks = MARK_BUTTONS if small and not done else ("❌", "⭕")
    empty = "•" if small and not done else "🔹"
    if not done:
        prompt = msg("mini_boards.place." + page.key, marks[seat], empty)
        if page.key == "echo" and len(state["order"][seat]) == 3:
            prompt = msg("mini_boards.fade", marks[seat])
        page.line(prompt, gap=True)

    tiles = []
    for y, row in enumerate(view.grid):
        cells = []
        for x, cell in enumerate(row):
            action = "-" if done else view.rows[y][x][1]
            if cell.startswith(("🟩", "🟧")):
                label = "🟧" if page.key == "misere" else "🟩"
            elif cell.endswith(("❌", "⭕")):
                owner = int(cell.endswith("⭕"))
                label = marks[owner]
                if small and not done:
                    action = f"!piece{owner}"
                    if cell.startswith("🟨"):
                        label = "⏳" + label
            else:
                label = "▫️" if done else empty
            cells.append((label, action))
        if small and not done:
            page.row([page.button(label, action, literal=True) for label, action in cells])
        else:
            tiles.append(cells)
    if tiles:
        _board(page, tiles, static=done)
    if done:
        _finish(page, view, state)


def _reversi(page, view, state, done):
    # A resignation replaces the usual score line with a player name.
    score = msg(
        "mini.score",
        page.pair.icons[0] + " ⚫",
        state["board"].count(0),
        page.pair.icons[1] + " ⚪",
        state["board"].count(1),
    )
    if done:
        page.line(score, gap=True)
    else:
        disc = ("⚫", "⚪")[state["turn"]]
        prompt = msg("mini_boards.flip", disc)
        if state["passed"]:
            prompt = msg("mini_boards.pass", page.pair.icons[1 - state["turn"]], disc)
        page.line(score, prompt, gap=True)
    tiles = [
        [
            ("▫️" if not cell or (done and cell == "🟢") else cell, "-" if done else view.rows[y][x][1])
            for x, cell in enumerate(row)
        ]
        for y, row in enumerate(view.grid)
    ]
    _board(page, tiles, static=done)
    if done and "_retired" not in state:
        # The status repeats the same counts, so keep only the finish reason.
        page.line(user_html(view.lines[-1]), gap=True)


def _boxes(page, view, state, done):
    score = msg(
        "mini.score",
        page.pair.icons[0],
        state["owners"].count(0),
        page.pair.icons[1],
        state["owners"].count(1),
    )
    if done:
        page.line(score, gap=True)
    elif state["claimed"]:
        page.line(score, msg("mini_boards.extra", state["claimed"]), gap=True)
    else:
        page.line(score, msg("mini_boards.connect"), gap=True)
    # Vertex, open edge, closed edge and free centre have distinct silhouettes.
    # Every glyph has one emoji advance, including an owner's animal in a box.
    glyphs = {"•": "🟠", "+": "▫️" if done else "✳️", "━": "🟧", "┃": "🟧", "": "▫️"}
    tiles = [
        [(glyphs.get(cell, cell), "-" if done else view.rows[y][x][1]) for x, cell in enumerate(row)]
        for y, row in enumerate(view.grid)
    ]
    _board(page, tiles, static=done)


def checker_prompt(view, state, *, giveaway=False):
    """Use only the targets actually offered. Both sides share the same tap glyph."""
    if state["selected"]:
        return "🔵 " + view.status.replace("×", "❎")
    choices = {label for row in view.rows for label, action in row if action.startswith("s")}
    disc = "🔘" if choices & {"⚪", "⚫"} else ""
    if choices & {"♕", "♛"}:
        disc = msg("mini_boards.man_or_king") if disc else "👑"
    if view.status.startswith(msg("boards.draughts.you_must_capture")):
        return msg("mini_boards.forced", disc)
    if giveaway and not state["last"]:
        return msg("mini_boards.giveaway", disc)
    return msg("mini_boards.choose_checker", disc)


def _pieces(page, view, state, done):
    info = "" if "_retired" in state else user_html(view.lines[0])
    if state["last"]:
        info += (" · " if info else "") + user_html(state["last"].replace("–", "→"))
    if done:
        if info:
            page.line(info, gap=True)
    else:
        colour = draughts.PIECES[draughts._colors(state)[state["turn"]]]
        prompt = checker_prompt(view, state, giveaway=page.key == "giveaway")
        page.line(info, colour + " " + user_html(prompt), gap=True)

    tiles = []
    for y, row in enumerate(view.grid):
        cells = []
        for x, tile in enumerate(row):
            if done:
                label, action = tile.removeprefix("🟦").removeprefix("🟩"), "-"
            else:
                label, action = view.rows[y][x]
            if label in ("", "·"):
                # Only odd squares are playable in draughts. A dark placeholder
                # next to a black disc nearly disappears in incoming bubbles.
                squares = ("▪️", "▫️")
                label = squares[(x + y) % 2]
            elif action.startswith("s"):
                label = "👑" if label in ("♕", "♛") else "🔘"
            elif label == "×":
                label = "❎"
            cells.append((label, action))
        tiles.append(cells)
    _board(page, tiles, static=done)
    if done:
        _finish(page, view, state)
        return
    for row in view.rows[8:]:
        page.inline([page.button(label, action) for label, action in row])


def render(page, view, state, done):
    if page.key in _LINES:
        _lines(page, view, state, done)
    elif page.key == "chess":
        mini_photo.chess(page, view, state, done)
    elif page.key in DRAUGHTS:
        _pieces(page, view, state, done)
    elif page.key == "reversi":
        _reversi(page, view, state, done)
    elif page.key == "boxes":
        _boxes(page, view, state, done)
    else:
        raise KeyError(page.key)
