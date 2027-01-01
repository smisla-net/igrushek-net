"""Compact layouts for three in a row, four in a row, codes and mines."""

from html import escape

from app.delivery.emoji_delivery import user_html
from app.games.duels import puzzles
from app.games.tactics import mines
from app.games.tactics.field import address
from app.locales import msg
from app.play.mini_page import MARK_BUTTONS


def _marks(page, view, state, done):
    if not done:
        page.line(msg("mini.place", MARK_BUTTONS[state["turn"]]), gap=True)
    for y, row in enumerate(view.grid):
        buttons = []
        for x, cell in enumerate(row):
            action = "-" if done else view.rows[y][x][1]
            if cell in ("", "·"):
                buttons.append(page.button("•", action))
            else:
                seat = int(cell.endswith("⭕"))
                label = MARK_BUTTONS[seat]
                if cell.startswith("🟩"):
                    label = "★ " + label
                buttons.append(page.button(label, f"!piece{seat}", ("primary", "success")[seat]))
        page.row(buttons)


def _four(page, view, state, done):
    if not page.rich:
        # A short, fixed-width recovery board for clients without Rich media.
        # Use letters and digits of equal advance, never a wrapping emoji grid.
        cells = {"🔴": "X", "🟡": "O", "": "·"}
        lines = [" ".join(cells[c.removeprefix("🟩")] for c in row) for row in view.grid]
        page.line("<pre>" + "\n".join([*lines, "1 2 3 4 5 6 7"]) + "</pre>", "🔴 X · 🟡 O")
    if done:
        if "_retired" not in state:
            page.line(user_html(view.status), gap=True)
        return
    hint = "mini.photo.connect" if page.overview else "mini.drop"
    page.line(msg(hint, ("🔴", "🟡")[state["turn"]]), gap=True)
    if not page.overview:
        page.keys.append([page.button(label, action) for label, action in view.rows[0]])


def _cipher(page, view, state, done):
    # The classic board is trimmed for space. The log here must go back to
    # guess one even when the two players have made fourteen guesses.
    attempts = list(puzzles.public_attempts(state))
    solved = any(exact == 3 for _, _, exact, _ in attempts)
    lines = [
        ("🎯 " if done and exact == 3 else "")
        + msg("mini.feedback", page.pair.icons[seat], number, exact, moved)
        for seat, number, exact, moved in attempts
    ]
    if done:
        if "_retired" not in state:
            if solved and state["result"] == 2:
                page.line(msg("mini.both_solved", len(state["guesses"][0])), gap=True)
            else:
                outcome = view.status.splitlines()[0]
                page.line(("🎉 " if solved else "") + escape(outcome), gap=True)
        a, b = page.pair.icons
        left, right = state["codes"]
        page.line(msg("mini.reveal", a, escape(left), b, escape(right)), gap=True)
        if page.rich:
            page.history(msg("mini.photo.all_guesses", len(lines)), lines)
        else:
            page.line(*lines, gap=True)
        return

    turn, draft = state["turn"], state["draft"]
    if page.overview:
        # The image shows all guesses of the active player, the disclosure shows both.
        page.line(msg("mini.photo.attempt", len(state["guesses"][turn]) + 1))
        if solved:
            page.line(msg("mini.solved"))
        page.history(msg("mini.photo.all_guesses", len(lines)), lines)
        page.extra.append(page.button(msg("mini.notes"), "?notes"))
        return

    own = [line for entry, line in zip(attempts, lines, strict=True) if entry[0] == turn]
    page.line(*own, gap=True)
    page.history(msg("mini.photo.all_guesses", len(lines)), lines)
    prompt = ("mini.digit1", "mini.digit2", "mini.digit3")[len(draft)]
    attempt = msg("mini.attempt", len(own) + 1, " ".join(draft.ljust(3, "□")))
    page.line(attempt, msg("mini.solved" if solved else prompt), gap=True)
    numbers = [page.button(str(i), action) for i, (_, action) in enumerate(view.rows[0], 1)]
    page.keys.extend([numbers[:3], numbers[3:]])
    tools = [page.button(msg("mini.code"), "?code"), page.button(msg("mini.notes"), "?notes")]
    if draft:
        tools.append(page.button(msg("mini.undo"), "undo"))
    page.keys.append(tools)


def relative_clue(text, pos):
    """Use directions from the tapped square on boards with no axis labels."""
    row, column = divmod(pos, mines.SIZE)
    for other in mines.NEIGHBORS[pos] | {pos}:
        y, x = divmod(other, mines.SIZE)
        arrow = ("↖↑↗", "←◎→", "↙↓↘")[y - row + 1][x - column + 1]
        text = text.replace(address(other, mines.SIZE), arrow)
    return text


def _mines(page, view, state, done):
    marking = state["flag_mode"] and not done
    private = mines.is_private(state)
    full = not private and len(state.get("flags", ())) >= mines.flag_limit(len(state["open"]))
    if last := state.get("last_open"):
        count = last["safe"]
        if count > 1:
            result = msg("mini.opened_area", count)
        else:
            result = msg("tactics.mines.safe_1_for_the_move" if count else "tactics.mines.mine_2")
        actor = page.pair.icons[last["seat"]]
        if "pos" in last:  # Previous games only saved the move's outcome.
            actor += " " + address(last["pos"], mines.SIZE, axis=view.coords)
        page.line(f"{actor} · {result}", gap=True)
    if done:
        if "flag_bonus" in state:
            page.line(msg("mini.bonus", *state["flag_bonus"]))
        return
    if page.overview:
        if private:
            page.extra.extend(
                page.button(label, action)
                for label, action in view.rows[mines.SIZE]
                if action == "?flags"
            )
        if marking:
            page.line(msg("mini.predict" if private else "mini.photo.marking"))
        else:
            page.line(msg("mini.photo.mine_live" if state["open"] else "mini.photo.mine_hint"))
        return
    if marking:
        prompt = "mini.predict" if private else "mini.mark"
        if full:
            prompt = "mini.unflag"
    else:
        prompt = "mini.open" if state["open"] else "mini.safe"
    exploded = sum(cell == "💥" for row in view.grid for cell in row)
    page.line(msg("mini.left", mines.COUNT - exploded) + msg(prompt).replace("🔵", "•"))
    for y, row in enumerate(view.grid):
        buttons = []
        for x, cell in enumerate(row):
            action = view.rows[y][x][1]
            style = None
            if action == "-":
                action = f"!cell{y * mines.SIZE + x}"
            elif marking:
                style = "success"
            glyph = "•" if cell == "·" else cell or mines.BLANK
            buttons.append(page.button(glyph, action, style))
        page.keys.append(buttons)
    page.keys.append([page.button(label, action) for label, action in view.rows[mines.SIZE]])


_RENDERERS = {"ttt": _marks, "four": _four, "cipher": _cipher, "mines": _mines}
GAMES = frozenset(_RENDERERS)


def guide(key):
    return msg("mini.guide." + key)


def render(page, view, state, done):
    _RENDERERS[page.key](page, view, state, done)
