"""Mini tactics. Fields and buttons come from the localized, public View only."""

from app.delivery.emoji_delivery import user_html
from app.games.tactics import capture, dig, mines, radio, stars
from app.games.tactics.field import address
from app.locales import msg

_EMPTY = "◻️"
_AXES = {"courier", "capture", "trail", "dig"}


def _text(page, *lines, gap=True):
    """Keep display text literal, including puzzle content and fixed-width emoji."""
    plain = [user_html(part) for line in lines for part in line.splitlines()]
    if plain:
        page.line(*plain, gap=gap)


def _rows(page, rows):
    """Long label pairs, with private actions always visible outside the help panel."""
    for row in rows:
        width = 1 if any(len(label) > 12 for label, _ in row) else 2
        for start in range(0, len(row), width):
            page.row([page.button(label, action) for label, action in row[start : start + width]])


def _map(page, view, symbols):
    grid = view.grid

    def glyph(cell):
        if cell.isdigit():
            return f"{cell}️⃣"
        return symbols.get(cell, cell or _EMPTY)

    if page.key in _AXES:
        # The coordinates match the private charts. Leave a full glyph on
        # either side of the row number so it cannot look like a target.
        gap = "  "
        letters = [address(i, len(grid), axis=view.coords)[0] for i in range(len(grid))]
        heading = "   " + gap.join(f" {c} " for c in letters)
        _text(
            page,
            heading,
            *(f"{n}  " + gap.join(map(glyph, row)) for n, row in enumerate(grid, 1)),
            gap=True,
        )
    else:
        _text(page, *(" ".join(map(glyph, row)) for row in grid))


def _field(page, view, done, symbols):
    """Wide active maps need inline targets. Ordinary keyboards preserve the same geometry."""
    if done and not (page.rich and len(view.grid) > 4 and page.key in _AXES):
        _map(page, view, symbols)
        return
    links = []
    for row, cells in enumerate(view.grid):
        # Keep axes and row geometry for the final shot. The finished public
        # grid has no live controls, and must not query either hidden fleet.
        controls = [("", "-")] * len(cells) if done else view.rows[row]
        tiles = []
        buttons = []
        for cell, (_, action) in zip(cells, controls, strict=True):
            tile = symbols.get(cell, cell or _EMPTY)
            if page.rich and len(cells) > 4:
                tiles.append(page.tile(f"  {tile}  ", action))
            else:
                style = None if action == "-" else "success" if cell == "🏺" else "primary"
                buttons.append(page.button(tile, action, style, literal=True))
        if tiles:
            line = " ".join(tiles)
            if page.key in _AXES:
                line = str(len(links) + 1) + " " + line
            links.append(line)
        else:
            page.row(buttons)
    if links:
        if page.key in _AXES:
            cols = [address(i, len(links), axis=view.coords)[0] for i in range(len(links))]
            links.insert(0, "  " + " ".join(f"    {c}    " for c in cols))
        page.grid(links)


def fleet_tools(page):
    return [page.button(msg("mini_tactics." + name), "?" + name) for name in ("map", "fleet")]


def _fleet(page, view, state, done):
    # The radar switches sides on a miss. Keep the last shot separate from
    # the two ship counts, and always label the opponent on the new board.
    _text(page, view.lines[-2], *view.lines[1:-2])
    if done:
        _text(page, view.lines[-1], gap=False)
        return
    if page.overview:
        _text(page, msg("mini_tactics.fleet_start", msg("mini.photo.shoot")), gap=False)
        return
    _text(page, msg("mini_tactics.fleet_aim", enemy=page.pair.icons[1 - state["turn"]]), gap=False)
    for row, (cells, controls) in enumerate(zip(view.grid, view.rows[:-1], strict=True)):
        buttons = []
        for col, (cell, (_, action)) in enumerate(zip(cells, controls, strict=True)):
            # Telegram dims disabled symbols almost to black in a dark theme.
            # Only a previously fired shot can be inspected. Water stays inert.
            if cell in ("🔹", "💥", "☠️"):
                action = f"!shot{row * len(cells) + col}"
            buttons.append(page.button("•" if cell == "·" else cell or mines.BLANK, action))
        page.keys.append(buttons)
    page.keys.append(fleet_tools(page))


def radio_tools(page):
    return [
        page.button(msg("mini.photo.radar"), "?radar"),
        page.button(msg("mini_tactics.brief"), "?brief"),
    ]


def _radio(page, view, state, done):
    if done:
        # The docking log already contains the final step count.
        if state["result"] == 3:
            _text(page, view.status)
        else:
            _text(page, view.lines[1], view.status)
        return
    course = state["course"]
    if course is None:
        prompt = msg("mini_tactics.radio_course")
    elif course == radio.PORT:
        prompt = (
            msg("mini_tactics.radio_port", msg("mini.photo.helm"))
            if page.overview
            else msg("mini_tactics.radio_dock")
        )
    else:
        prompt = msg(
            "mini_tactics.radio_check" if state["power"] else "mini_tactics.radio_empty",
            dest=address(course, radio.SIZE, axis=view.coords),
        )
    route = msg(
        "mini_tactics.radio_route",
        start=address(state["pos"], radio.SIZE, axis=view.coords),
        end=address(radio.PORT, radio.SIZE, axis=view.coords),
        fuel=state["fuel"],
        power=state["power"],
    )
    _text(page, route, view.lines[2], prompt, gap=False)
    if page.overview:
        return
    if course is None:
        page.keys.append([page.button(label, action) for label, action in view.rows[0]])
        page.keys.append(radio_tools(page))
    else:
        page.keys.append(
            [
                page.button(label if course == radio.PORT else msg("mini_tactics." + action), action)
                for label, action in view.rows[0]
            ]
        )
        page.keys.append([*radio_tools(page), page.button(msg("mini_tactics.back"), "back")])


def _capture(page, view, state, done):
    _text(page, "  ·  ".join(view.lines[:2]))
    if state["log"]:
        # The last move also explains when the other player has to pass.
        _text(page, view.status.splitlines()[0], gap=False)
    if not done:
        seat = state["turn"]
        _text(page, msg("mini_tactics.capture", player=page.pair.icons[seat], color=capture.TOKENS[seat]))
    _field(page, view, done, {"🟦🏰": "🟦", "🟧🏰": "🟧", "+": "✳️"})


def _courier(page, view, state, done):
    _text(page, view.lines[0] + " · " + view.lines[-1], " · ".join(view.lines[1:3]))
    # A goal may be under a courier. Addresses above show both destinations,
    # while each square on the map stays exactly one token wide.
    symbols = {actor + goal: actor for actor in (*page.pair.icons, "🤝") for goal in ("🔵", "🟠")}
    _map(page, view, symbols)
    collision = state["pos"][0] == state["pos"][1]
    if collision:
        _text(page, msg("mini_tactics.collision"))
    # The public recap lists the moves, an optional collision, then deliveries.
    # Keep the receipts even when the next destination has already been drawn.
    receipts = view.status.splitlines()[1 + int(collision) : len(state["last"].splitlines())]
    if receipts:
        _text(page, " · ".join(receipts), gap=not collision)
    if not done:
        _text(page, msg("mini_tactics.courier"), gap=not (collision or receipts))
        page.inline([page.button(label, action) for label, action in view.rows[-1]])
        for row in view.rows[:2]:
            page.row([page.button(label.replace(" ", ""), action, "primary") for label, action in row])


def _trail(page, view, state, done):
    _text(page, "  ·  ".join(view.lines[:2]))
    phase = state["phase"]
    if done:
        _map(page, view, {})
        _text(page, view.status, view.lines[-1])
    elif phase == "hide":
        if state["owner"]:
            # Only the first completed hunt is public at the role change.
            _text(page, view.status.splitlines()[0])
        _text(page, msg("mini_tactics.hide"))
        _field(page, view, False, {"·": "🔵"})
    else:
        # Never infer the availability of the lie from private state.
        if phase == "hint" or state["clues"] or state["owner"]:
            _text(page, view.status.splitlines()[0])
        _text(page, msg("mini_tactics.walk" if phase == "walk" else "mini_tactics.hint"))
        _map(page, view, {})
        _rows(page, view.rows[-1:])
        _rows(page, view.rows[:-1])


def _dig(page, view, state, done):
    _text(page, "  ·  ".join(view.lines[:2]))
    if not done:
        if any("🏺" in row for row in view.grid):
            prompt = "mini_tactics.tomb"
        elif dig.DAYS - state["rounds"] <= 2 - len(state["opened"]):
            prompt = "mini_tactics.last_chance"
        else:
            prompt = "mini_tactics.survey"
        _text(page, msg(prompt))
    _field(page, view, done, {"·": "•"})
    if done:
        _text(page, view.status, view.lines[-1])
    else:
        _rows(page, view.rows[-1:])


def _ferry(page, view, state, done):
    _text(page, view.lines[0] + " · " + view.lines[-1])
    if done:
        _text(page, view.status)
        return
    if state["rounds"]:
        # The previous departure includes the breakdown and any overload.
        _text(page, *view.status.splitlines()[:2])
    _text(page, msg("mini_tactics.sail"))
    lines = []
    for (boat, seats, fare), row in zip(view.grid, view.rows[:-1], strict=True):
        info = msg("mini_tactics.capacity", boat=boat, seats=seats, fare=fare)
        if page.rich:
            # Tiny numbers embedded beside the fare look like more prices.
            # Give each ferry a full-width row with its own touch targets.
            _text(page, info)
        else:
            lines.append(user_html(info))
        page.row([page.button(f"{boat} · {n}", a) for n, (_, a) in enumerate(row, 1)])
    if lines:
        page.line(*lines, gap=True)
    page.inline([page.button(label, action) for label, action in view.rows[-1]])


def _stars(page, view, state, done):
    moves = msg("mini_tactics.used", state["moves"], stars.LIMIT) if done else view.lines[1]
    _text(page, "  ·  ".join([view.lines[0], moves]))
    if not done:
        _text(page, msg("mini_tactics.horizontal" if state["turn"] == 0 else "mini_tactics.vertical"))
    _field(page, view, done, {"·": _EMPTY if done else "•"})


def _fifth(page, view, state, done):
    if done:
        _text(page, view.status)
        return
    _text(page, "  ·  ".join(view.lines[:2]), view.lines[2] + "  ·  " + view.lines[-1])
    if any(letter != "?" for letter in view.grid[0]):
        _text(page, msg("mini_tactics.letters", letters="  ".join(view.grid[0])))
    round_no = state["rounds"]
    if round_no:
        _text(page, *view.status.splitlines()[1 : 1 + round_no])
    prompt = (
        msg("mini_tactics.final_word")
        if round_no == 3
        else msg(
            "mini_tactics.check_word" if round_no else "mini_tactics.first_test",
            captain=page.pair.icons[round_no % 2],
        )
    )
    _text(page, prompt)
    page.inline([page.button(label, action) for label, action in view.rows[-1]])
    _rows(page, [view.rows[0]])


def _fake(page, view, state, done):
    # The public prompt contains only the selected headline after publication,
    # and the previous verdict is the only source of a revealed answer.
    if done:
        _text(page, view.lines[1], view.status)
        return
    writing = view.rows[-1][0][1] == "?cards"
    parts = view.status.split("\n\n")
    _text(page, view.lines[0] + " · " + view.lines[1])
    if writing and state["last"]:
        _text(page, parts.pop(0), gap=False)
    # The phase line already includes the number of this round.
    _text(page, parts[0].partition("\n")[2] or parts[0])
    if writing:
        key = "author" if state["lies"][state["turn"]] else "honest"
        _text(page, view.lines[2], msg("mini_tactics." + key))
        page.inline([page.button(label, action, "primary") for label, action in view.rows[-1]])
        _rows(page, view.rows[:-1])
    else:
        _text(page, parts[1].splitlines()[0])
        _text(
            page,
            msg("mini_tactics.judge" if state["boost"][state["turn"]] else "mini_tactics.judge_once"),
            gap=False,
        )
        _rows(page, view.rows)


_RENDER = {
    "fleet": _fleet,
    "radio": _radio,
    "capture": _capture,
    "courier": _courier,
    "trail": _trail,
    "dig": _dig,
    "ferry": _ferry,
    "stars": _stars,
    "fifth": _fifth,
    "fake": _fake,
}
GAMES = frozenset(_RENDER)


def guide(key):
    return msg("mini_tactics.guide." + key)


def render(page, view, state, done):
    # A resignation is not the engine's normal reveal. The shared header
    # already identifies who left and who won.
    if "_retired" not in state:
        _RENDER[page.key](page, view, state, done)
