"""Compact puzzle boards. The public View owns every playable square."""

from html import escape

from app.delivery.emoji_delivery import user_html
from app.games.arcade.snake import HEAD
from app.locales import msg


def guide(key):
    return msg("mini_arcade.guide." + key)


def _score(page, state):
    a, b = page.pair.icons
    left, right = state["scores"]
    return msg("mini.score", a, left, b, right)


def _slide(page, view, state, done):
    if not done:
        page.line(msg("mini_arcade.slide", state["remaining"]), gap=True)
        page.line(msg("mini_arcade.slide_goal"))
    for y, row in enumerate(view.grid):
        cells = []
        for x, tile in enumerate(row):
            number = tile.removeprefix("🟩")
            label, action = (number, "-") if done else view.rows[y][x]
            if not number:
                label = "□"
            # A tile can be in place and still have to move. Keep the arrow
            # beside the mark on both clients, as on the private board.
            if tile.startswith("🟩"):
                label = "✅" + label
            cells.append(page.button(label, action, literal=True))
        page.row(cells)


def _sudoku(page, view, state, done):
    selected = state["selected"] if not done else -1
    feedback = state.get("feedback")
    page.line(_score(page, state), gap=True)
    if state["last"] and "_retired" not in state:
        page.line(escape(view.lines[1]))
    if not done:
        page.line(msg("mini_arcade.digit" if selected >= 0 else "mini_arcade.square"))
    if selected >= 0:
        # Once a square is selected, the board has no active cells. Keep the
        # 2×2 boxes visible above the four digits, even in the plain fallback.
        lines = []
        for y, row in enumerate(view.grid):
            cells = []
            for x, tile in enumerate(row):
                digit = tile[1:]
                label = f"{digit}️⃣" if digit else "◻️"
                cells.append("🔵" if y * 4 + x == selected else label)
            lines.append(user_html(" ".join(cells[:2]) + "   " + " ".join(cells[2:])))
            if y == 1:
                lines.append("")
        page.line(*lines, gap=True)
        page.row([page.button(n, action, "success") for n, action in view.rows[4]])
        page.inline([page.button(msg("mini_arcade.change_cell"), "cancel")])
        return
    for y, row in enumerate(view.grid):
        cells = []
        for x, tile in enumerate(row):
            index = y * 4 + x
            digit = tile[1:]
            action = "-" if done else view.rows[y][x][1]
            label = digit or ("+" if action != "-" else "·")
            style = None
            if feedback and index == feedback["cell"]:
                style = "success" if feedback["correct"] else "danger"
                if page.rich:
                    label = ("✓" if feedback["correct"] else "×") + label
            elif action != "-":
                style = "primary"
            cells.append(page.button(label, action, style, literal=True))
        page.row(cells)


def _merge(page, view, state, done):
    selected = state["selected"] if not done else -1
    page.line(_score(page, state), gap=True)
    if state["last"] and selected < 0 and "_retired" not in state:
        page.line(escape(view.lines[1 if done else 2]))
    if not done:
        if selected < 0:
            page.line(msg("mini_arcade.merge"))
        else:
            number = state["board"][selected]
            page.line(msg("mini_arcade.neighbour", number, number * 2))
    for y, row in enumerate(view.grid):
        cells = []
        for x, tile in enumerate(row):
            action = "-" if done else view.rows[y][x][1]
            if tile.startswith("🟦"):
                style = "primary"
            else:
                style = "success" if action != "-" else None
            label = tile.lstrip("🟦🟩") or "·"
            if tile.startswith("🟦"):
                label = f"[{label}]"
            elif action != "-" and selected >= 0:
                label = "›" + label
            cells.append(page.button(label, action, style, literal=True))
        page.row(cells)
    if selected >= 0:
        page.inline([page.button(msg("mini_arcade.change_number"), "cancel")])


def _pipes(page, view, state, done):
    if "_retired" not in state:
        page.line(escape(view.lines[0]), user_html(view.lines[1]), gap=True)
    if not done:
        y, x = divmod(state["sink"], 4)
        sink_wet = view.grid[y][x].startswith("🟦")
        page.line(msg("mini_arcade.detour" if sink_wet else "mini_arcade.rotate"))
    for y, row in enumerate(view.grid):
        cells = []
        for x, tile in enumerate(row):
            action = "-" if done else view.rows[y][x][1]
            # Keep fixed endpoints recognisable on the narrowest screens.
            # The line above the board also repeats their outlet directions.
            shape = tile.removeprefix("🟦")
            label = shape[0] if shape.startswith(("💧", "🌱")) else shape
            style = "primary" if tile.startswith("🟦") else None
            if style and label == shape:
                label = "🔹" + label
            cells.append(page.button(label, action, style, literal=True))
        page.row(cells)


def _snake(page, view, state, done):
    if "_retired" not in state:
        page.line(user_html(view.lines[0]), gap=True)
    if not done:
        page.line(user_html(msg("mini_arcade.snake", HEAD[state["turn"]], state["remaining"])), gap=True)
    # Only four direction keys for the entire 7×7 area. Preserve the fruit
    # or the vacating tail when the engine also marks a legal move there.
    lines = []
    for row in view.grid:
        labels = [cell.removeprefix("🟩") or ("🟢" if cell else "▫️") for cell in row]
        lines.append(user_html("  ".join(labels)))
    page.line(*lines, gap=True)
    if not done:
        page.row(
            [
                page.button(label if action != "-" else "×", action, literal=True)
                for label, action in view.rows[0]
            ]
        )


_RENDERERS = {"slide": _slide, "sudoku": _sudoku, "merge": _merge, "pipes": _pipes, "snake": _snake}
GAMES = frozenset(_RENDERERS)


def render(page, view, state, done):
    _RENDERERS[page.key](page, view, state, done)
    if done and "_retired" not in state:
        page.line(escape(view.status), gap=True)
