"""Public status panels, full board images and native move controls."""

from app.delivery.emoji_delivery import user_html
from app.games.duels import puzzles
from app.games.tactics import fleet, mines
from app.graphics import mini_art
from app.locales import msg

_OPEN = {
    "chess": "play",
    "mines": "open",
    "cipher": "type",
    "fleet": "shoot",
    "radio": "route",
    "wave": "letters",
    "rps": "gesture",
    "four": "column",
}
GAMES = frozenset(_OPEN)
# A playable keyboard or an alphabet needs more space than the overview.
_COMPACT = frozenset({"mines", "cipher", "fleet", "wave"})
BELOW_TITLE = frozenset({"radio", "fleet", "wave", "four", "rps"})
_PUBLIC_SCORES = frozenset(
    {
        "elements",
        "pairs",
        "bluff",
        "twenty",
        "unique",
        "balloon",
        "auction",
        "sudoku",
        "merge",
        "clues",
        "letters",
    }
)
_MARKS = frozenset({"ttt", "tttfour", "tttfive", "gomoku", "echo", "misere"})
_CHECKERS = frozenset({"draughts", "giveaway", "pool"})


def wants_image(m):
    return m["game"] in GAMES or m["state"].get("_mini") == "rich"


def _status(seats, key, state, view, title):
    """Explicit public projection. Keep secret hands, codes and drafts out of the renderer."""
    values = ()
    caption = ""
    if key == "fleet":
        values = tuple(
            (fleet._afloat(state, seat), len(shots)) for seat, shots in enumerate(state["shots"])
        )
    elif key == "mines":
        values = tuple(state["scores"])
        exploded = sum(cell == "💥" for row in view.grid for cell in row)
        caption = msg("mini.photo.remaining", mines.COUNT - exploded)
    elif key == "cipher":
        # Only the public input and its author's previous guess, never the target.
        attempts = [a[1:] for a in puzzles.public_attempts(state) if a[0] == seats.turn]
        values = (" ".join(state["draft"].ljust(3, "–")), attempts[-1] if attempts else ())
        caption = msg("mini.photo.attempt", len(attempts) + 1).removeprefix("♻️ ")
    elif key == "wave":
        values = tuple(word.upper() for word in state["pair"])
        caption = msg("mini_duels.round", state["rounds"] + 1, 4)
    elif key in _MARKS:
        count = sum(cell.endswith(("❌", "⭕")) for row in view.grid for cell in row)
        caption = msg("mini.photo.cell_count", count, sum(map(len, view.grid)))
    elif key == "dig":
        caption = msg("mini.photo.revealed", len(state["opened"]), 2)
    elif key in _CHECKERS:
        caption = msg("mini.photo.turn_side")
    else:
        if key in _PUBLIC_SCORES and "scores" in state:
            values = tuple(state["scores"])
        if "rounds" in state and seats.result is None:
            caption = msg("mini.photo.round_no", state["rounds"] + 1)
    return mini_art.status(seats, key, values, caption or ("" if values else title))


def band_key(game, language):
    return f"strip:{game}:{language}"


def past_pairs(state):
    used = state["used"]
    return tuple(zip(used[::2], used[1::2], strict=True))


def fields(page, view, state, title):
    """Capture only the public data needed by the out-of-process renderer."""
    seats = mini_art.Seats(
        tuple(page.pair.names),
        page.pair.icons,
        state.get("turn"),
        state.get("result"),
        tuple(v is not None for v in state.get("pending", ())),
    )
    if page.key not in GAMES or (page.key in _COMPACT and not page.overview and seats.result is None):
        return _status(seats, page.key, state, view, title), None
    slide = None
    if page.key == "cipher":
        attempts = tuple(puzzles.public_attempts(state))
        field = mini_art.cipher(seats, attempts, "" if "result" in state else state["draft"])
    elif page.key == "four":
        field = mini_art.four(seats, view.grid)
    elif page.key == "fleet":
        shooter = state["turn"]
        radar = view.grid
        if "result" in state:
            radar = fleet.shot_chart(state, shooter)
            other = fleet.shot_chart(state, 1 - shooter)
            slide = mini_art.fleet(seats, other, view.coords, 1 - shooter)
        field = mini_art.fleet(seats, radar, view.coords, shooter)
    elif page.key == "radio":
        course = state["course"] if "result" not in state else None
        field = mini_art.radio(seats, view.grid, view.coords, tuple(state["visited"]), course)
    elif page.key == "wave":
        pair = tuple(word.upper() for word in state["pair"])
        field = mini_art.wave(seats, pair, past_pairs(state))
    elif page.key == "rps":
        last = tuple(row[-1].removeprefix("🟩") for row in view.grid) if state["history"] else ()
        field = mini_art.gestures(seats, tuple(state["scores"]), last, state["rounds"])
    else:
        field = mini_art.square(seats, view.grid, view.coords)
    return field, slide


def toggle(page, state):
    if "result" in state:
        return None if page.rich else page.button("↻", "!sync")
    if page.overview:
        label = "helm" if page.key == "radio" and state["course"] is not None else _OPEN[page.key]
        return page.button(msg("mini.photo." + label), "!keys")
    return page.button(msg("mini.photo.back"), "!rich")


def chess_hint(state, seat):
    if seat != state["turn"]:
        return msg("mini.photo.wait")
    if state["promotion"]:
        return msg("mini.photo.promote", state["promotion"][2:])
    if state["selected"]:
        return msg("mini.photo.target", state["selected"])
    if state.get("_mini") == "rich":
        return msg("mini.photo.start")
    return msg("mini.photo.origin")


def _chunk(page, choices, width):
    for start in range(0, len(choices), width):
        page.keys.append(choices[start : start + width])


def choosing(page, state):
    return (
        page.key == "chess"
        and page.rich
        and state.get("_mini") == "keys"
        and "result" not in state
        and not state.get("promotion")
    )


def prompt(state):
    if origin := state["selected"]:
        return msg("mini.photo.target", origin)
    return msg("mini.photo.origin")


def chess(page, view, state, done):
    """Never lay out 64 chess glyphs with a variable-width message font."""
    if done:
        if "_retired" not in state:
            page.line(user_html(view.status), gap=True)
        return
    seat, origin = state["turn"], state["selected"]
    details = []
    if view.status.startswith(msg("boards.chess.check")):
        details.append(msg("mini.photo.check"))
    if state["last"] and not choosing(page, state):
        details.append(msg("mini.photo.last", user_html(state["last"])))
    if details:
        page.line(" · ".join(details))
    if page.rich and state.get("_mini") == "rich":
        if origin:
            page.line(msg("mini.photo.selected", origin))
        return

    # A move label is derived only from the legal action the engine supplied.
    # An inactive piece or empty square is never an extra button.
    if promotion := state.get("promotion"):
        page.line(msg("mini.photo.promote", promotion[2:]), gap=True)
        symbols = dict(zip("qrbn", "♛♜♝♞" if seat else "♕♖♗♘", strict=True))
        _chunk(page, [page.button(f"{symbols[a[-1]]} {label}", a) for label, a in view.rows[0]], 2)
        extra = view.rows[1:]
    else:
        groups = ([], [])
        for row in view.rows[:8]:
            for label, action in row:
                if action == "-":
                    continue
                dest = action[-2:]
                if origin:
                    prefix = "× " if label == "🎯" else ""
                    if origin in ("e1", "e8") and dest[0] in "cg" and dest[1] == origin[1]:
                        rank = int(origin[1])
                        piece = (
                            view.grid[rank - 1][3]
                            if view.coords == "chess_flip"
                            else view.grid[8 - rank][4]
                        )
                        if piece.endswith(("♔", "♚")):
                            prefix = "O-O " if dest[0] == "g" else "O-O-O "
                    groups[0].append(page.button(prefix + dest, action))
                else:
                    # Keep pawns together in file order, independently of colour.
                    lane = int(label in ("♟", "♙"))
                    # Telegram turns U+265F into a dark raster emoji even on
                    # a dark background. Use a contour in the player's text
                    # colour. The studio icon still uses the side to move.
                    if lane:
                        label = "♙"
                    groups[lane].append(page.button(f"{label} {dest}", action))
        if not choosing(page, state):
            hint = prompt(state)
            if any(label == "🎯" for row in view.rows[:8] for label, _ in row):
                hint += " " + msg("mini.photo.capture")
            page.line(hint, gap=True)
        for group in groups:
            # Keep ranks of eight at 4 + 4. Five compact moves fit in one
            # row, but castling notation needs more width than a square.
            short = all(len(b.text) <= 4 for b in group)
            _chunk(page, group, 5 if short and (len(group) == 5 or len(group) > 8) else 4)
        extra = view.rows[8:]
    for row in extra:
        page.keys.append([page.button(label, action) for label, action in row if action != "-"])
