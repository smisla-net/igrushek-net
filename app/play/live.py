"""Playable keyboards built solely from the already public, localised View."""

from app.games.arcade.snake import DIRECTIONS, HEAD
from app.locales import msg
from app.model import Rows, View

# Public banner lines to keep next to the turn. Other games already explain
# everything needed for the next tap in their status, grid or personal alert.
_STATS = {
    "ttt": (0,),
    "tttfour": (0,),
    "tttfive": (0,),
    "gomoku": (0,),
    "misere": (0,),
    "echo": (0,),
    "four": (1,),
    "boxes": (0,),
    "reversi": (0,),
    "rps": (0,),
    "elements": (0,),
    "bluff": (0,),
    "twenty": (0,),
    "auction": (1,),
    "unique": (1,),
    "balloon": (1,),
    "letters": (1,),
    "clues": (0,),
    "fleet": (-2,),
    "stars": (0, 1),
    "radio": (0, 1),
    "dig": (0, 1),
    "capture": (0, 1),
    "trail": (0, 1),
    "fake": (1, 2, 3),
    "slide": (0,),
    "sudoku": (0, 1),
    "pipes": (0,),
    "snake": (0, 1),
    "merge": (0,),
}
PIECES = {"chess", "draughts", "pool", "giveaway"}


def orient(view: View, state) -> View:
    """Turn only the public projection. Squares in actions and logs stay absolute."""
    # Echo shares chess coordinates, but its 3×3 keypad has a fixed orientation.
    if view.coords != "chess" or state.get("turn") != 1 or len(view.grid) != 8:
        return view
    view.coords = "chess_flip"
    view.grid = [row[::-1] for row in reversed(view.grid)]
    # Promotion is a menu. Draw claims and cancellation sit below the board.
    board = view.rows[:8]
    if len(board) == 8 and all(len(row) == 8 for row in board):
        view.rows[:8] = [row[::-1] for row in reversed(board)]
    return view


def progress(key: str, view: View, icons: tuple[str, str]) -> str:
    lines, grid = view.lines, view.grid
    if key in PIECES:
        # The last line describes the selection. The middle line, when present,
        # is the previous move. The keyboard itself shows all legal destinations.
        info = lines[:-1]
    elif key == "mines":
        # Marking mode prepends one line and replaces the flag counter.
        info = lines[1:3] if lines[0].startswith(("🚩", "🔒")) else lines[:2]
    elif key == "courier":
        return "    ".join(lines[1:3]) + "\n" + lines[-1]
    elif key == "bullets":
        ammo = "   ".join(f"{row[0]} {row.count('🟡')}" for row in grid)
        info = [f"{lines[0]}  {ammo}", *lines[1:]]
    elif key == "fifth":
        return lines[1] + "   " + " ".join(grid[0])
    elif key == "ferry":
        heading = msg("play.seats_points_per_passenger")
        fares = "    ".join(f"{name}  {space}{fare}" for name, space, fare in grid)
        return lines[-1] + "\n" + heading + "\n" + fares
    elif key == "tug":
        rope = "".join("🚩" if "🚩" in c else "━" for c in grid[0])
        return f"{icons[0]}  {rope}  {icons[1]}"
    else:
        info = [lines[i] for i in _STATS.get(key, ()) if -len(lines) <= i < len(lines)]
    return ("\n" if key in {"radio", "snake", "fake", "sudoku"} else "   ·   ").join(
        line for line in info if line and line not in view.status
    )


def _snake(view: View, turn: int) -> Rows:
    # The engine marks legal cells in green, including an apple or a vacating
    # tail. Reuse its actions; never infer legality from an empty square.
    cells = [c for row in view.grid for c in row]
    head = cells.index(HEAD[turn])
    moves = {head + DIRECTIONS[a]: (arrow, a) for arrow, a in view.rows[0] if a != "-"}
    buttons = []
    for i, cell in enumerate(cells):
        if i in moves:
            arrow, action = moves[i]
            buttons.append((arrow.replace("\ufe0f", "") + "🍎" if "🍎" in cell else arrow, action))
        else:
            buttons.append((cell or "·", "-"))
    return [buttons[n : n + 7] for n in range(0, 49, 7)]


def field(key: str, view: View, turn: int | None) -> Rows:
    if key == "four":
        # Tap the numbered column or any empty space above its stack.
        columns = view.rows[0]
        return [
            [(cell, "-") if cell else ("·", columns[x][1]) for x, cell in enumerate(row)]
            for row in view.grid
        ] + [columns]
    if key == "snake":
        return _snake(view, turn)
    return view.rows


def style(key, view, y, x, action):
    if action.startswith("?"):
        return "primary"
    if key in PIECES and action.startswith(("s", "m")):
        return "primary" if action.startswith("s") else "success"
    if key == "snake" and action != "-":
        return "success"
    if key == "four" and y == len(view.grid) and action != "-":
        return "primary"
    if key in {"slide", "pipes", "sudoku"} and y < len(view.grid):
        cell = view.grid[y][x]
        if cell.startswith("🟩"):
            return "success"
        if cell.startswith("🟦"):
            return "primary"
        if cell.startswith("🟧"):
            return "danger"
    if key == "radio" and action in {"n", "e", "s", "w", "drift", "anchor"}:
        return "success"
    return None
