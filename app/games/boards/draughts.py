"""Russian, giveaway and pool draughts. One callback selects one leg of a capture."""

from functools import partial

from app.locales.resources import compose, source
from app.model import Game, Invalid, State, View

from .common import (
    DIAGONALS,
    check_turn,
    end_note,
    highlight,
    piece_keyboard,
    ray,
    rows_of,
    square,
)

PIECES = {".": "", "w": "⚪", "b": "⚫", "W": "♕", "B": "♛"}
NAMES = {square(i): i for i in range(64)}
LONG_DIAGONAL = range(7, 57, 7)
type Moves = dict[int, dict[int, int | None]]  # origin -> destination -> captured index, if any


def _start(colors: str) -> State:
    board = ["."] * 64
    for i in range(64):
        r, c = divmod(i, 8)
        if (r + c) % 2:
            board[i] = colors[1] if r < 3 else colors[0] if r > 4 else "."
    return {
        "colors": colors,
        "board": board,
        "turn": 0,
        "selected": "",
        "taken": [],
        "last": "",
        "seen": {},
        "quiet": 0,
        "stable": 0,
        "chase": 0,
        "road": 0,
    }


def _colors(state: State) -> str:
    # Matches created before pool was added always have White in seat one.
    return state.get("colors", "wb")


def _new() -> State:
    return _start("wb")


def _pool_new() -> State:
    return _start("bw")


def _jumps(board: list[str], origin: int, taken: list[int]) -> dict[int, int]:
    piece = board[origin]
    king = piece.isupper()
    jumps = {}
    for dr, dc in DIAGONALS:
        path = ray(origin, dr, dc)
        for enemy in path:
            if board[enemy] == ".":
                if king:
                    continue
                break
            # Captures stay on the board and block the ray until the turn ends.
            if enemy in taken or board[enemy].lower() == piece.lower():
                break
            for target in path:
                if board[target] != ".":
                    break
                jumps[target] = enemy
                if not king:
                    break
            break
    return jumps


def _captures(board: list[str], origin: int, taken: list[int]) -> dict[int, int]:
    jumps = _jumps(board, origin, taken)
    if len(jumps) == len(set(jumps.values())):
        return jumps

    # A flying king must turn if it can capture again after this victim.
    # Other initial directions are still legal, even if they take fewer pieces.
    continuing = {}
    for target, enemy in jumps.items():
        after = board.copy()
        after[target], after[origin] = after[origin], "."
        if _jumps(after, target, [*taken, enemy]):
            continuing[target] = enemy
    forced = set(continuing.values())
    return {dst: enemy for dst, enemy in jumps.items() if enemy not in forced or dst in continuing}


def _moves(state: State) -> Moves:
    board, player = state["board"], state["turn"]
    if state["taken"]:
        origin = NAMES[state["selected"]]
        jumps = _captures(board, origin, state["taken"])
        return {origin: jumps} if jumps else {}

    color = _colors(state)[player]
    own = [i for i, code in enumerate(board) if code.lower() == color]
    captures = {i: jumps for i in own if (jumps := _captures(board, i, []))}
    if captures:
        return captures

    moves: Moves = {}
    for origin in own:
        king = board[origin].isupper()
        for dr, dc in DIAGONALS:
            if not king and dr != (-1, 1)[player]:
                continue
            for target in ray(origin, dr, dc):
                if board[target] != ".":
                    break
                moves.setdefault(origin, {})[target] = None
                if not king:
                    break
    return moves


def _must_take(moves: Moves) -> bool:
    return any(victim is not None for choices in moves.values() for victim in choices.values())


def _view(state: State, *, giveaway: bool = False) -> View:
    board, player, selected = state["board"], state["turn"], state["selected"]
    cells = ["×" if i in state["taken"] else PIECES[p] for i, p in enumerate(board)]
    colors = _colors(state)
    counts = [
        sum(p.lower() == color and i not in state["taken"] for i, p in enumerate(board))
        for color in colors
    ]
    lines = [f"① {PIECES[colors[0]]} {counts[0]}    ② {PIECES[colors[1]]} {counts[1]}"]
    if state["last"]:
        lines.append(state["last"].replace("–", "→"))
    if "result" in state:
        status = end_note(state)
        if giveaway and state["result"] in (0, 1) and "_retired" not in state:
            status += compose("boards_draughts.view")
        return View(status, grid=rows_of(cells), lines=[*lines, *status.splitlines()], coords="chess")

    moves = _moves(state)
    forced = _must_take(moves)
    choices = {square(i) for i in (moves[NAMES[selected]] if selected else moves)}
    rows = piece_keyboard(cells, selected, choices, can_cancel=not state["taken"])
    if state["taken"]:
        prompt = compose("boards_draughts.view_line").format(selected=selected)
    elif selected:
        label = (
            compose("boards_draughts.view_2")
            if board[NAMES[selected]].isupper()
            else compose("boards_draughts.view_3")
        )
        action = (
            source("boards.draughts.tap_to_capture") if forced else source("boards.draughts.tap_to_move")
        )
        prompt = compose("boards_draughts.view_line_2").format(
            label=label, selected=selected, action=action
        )
    else:
        color = (
            compose("boards_draughts.view_4")
            if colors[player] == "w"
            else compose("boards_draughts.view_5")
        )
        prompt = compose("boards_draughts.view_line_3").format(color=color)
        if forced:
            prompt = compose("boards_draughts.view_6")
        elif not state["last"]:
            goal = (
                source("boards.draughts.lose_all_your_pieces_or")
                if giveaway
                else source("boards.draughts.capture_or_block_all_opposing")
            )
            prompt += compose("boards_draughts.view_line_4").format(goal=goal)
    if state["taken"]:
        lines.append(compose("boards_draughts.view_line_5").format(value1=len(state["taken"])))
    else:
        lines.append(
            compose("boards_draughts.view_line_6").format(selected=selected)
            if selected
            else compose("boards_draughts.view_line_7").format(value1=len(choices))
        )
    return View(
        prompt,
        rows,
        highlight(cells, selected, choices),
        lines,
        coords="chess",
    )


def _signature(state: State) -> str:
    return str(state["turn"]) + "".join(state["board"])


def _pool_draw(state: State, changed: bool) -> str:
    if changed:
        state.update(stable=0, chase=0, road=0)
        return ""
    board = state["board"]
    state["stable"] += 1
    if board.count(".") == 60 and sorted((board.count("B"), board.count("W"))) == [1, 3]:
        lone = "B" if board.count("B") == 1 else "W"
        moved = _colors(state)[1 - state["turn"]].upper()
        state["chase"] += int(moved == lone)
        if state["chase"] >= 13:
            return source("boards.draughts.the_lone_king_survived_13")
        if [board[i] for i in LONG_DIAGONAL if board[i] != "."] == [lone]:
            state["road"] += int(moved != lone)
            if state["road"] >= 5:
                return source("boards.draughts.5_moves_on_the_long")
        else:
            state["road"] = 0
    if state["stable"] >= 60:
        return source("boards.draughts.30_moves_without_a_capture")
    return ""


def _draw(state: State, giveaway: bool, king: bool, capture: bool, promotion: bool, reply: Moves) -> str:
    # Counters tick only after a whole move. Keys include the next side to play.
    if capture or not king:
        state["seen"].clear()
    key = _signature(state)
    seen = state["seen"]
    seen[key] = seen.get(key, 0) + 1
    if seen[key] >= 3:
        return source("boards.common.threefold_repetition")
    if _colors(state) == "bw":
        return _pool_draw(state, capture or promotion)

    board = state["board"]
    total = 64 - board.count(".")
    state["quiet"] = state["quiet"] + 1 if king and not capture else 0
    limit = 25 if not giveaway and total in (6, 7) else 15
    if state["quiet"] >= 2 * limit:
        return compose("boards_draughts.draw_line").format(limit=limit)
    if giveaway:
        return ""

    state["stable"] = 0 if capture or promotion else state["stable"] + 1
    if total <= 7 and "W" in board and "B" in board:
        limit = 5 if total <= 3 else 30 if total <= 5 else 60
        if state["stable"] >= 2 * limit:
            return compose("boards_draughts.draw_line_2").format(limit=limit)

    # Against a lone king the stronger side has its own move allowance.
    # The shorter count applies when the lone king holds a1–h8 alone.
    if capture:
        state.update(chase=0, road=0)
        return ""
    for side, color in enumerate("WB"):
        enemy = "BW"[side]
        if board.count(enemy) != 1 or enemy.lower() in board:
            continue
        if board.count(color) >= 3 and not promotion:
            state["chase"] += int(side != state["turn"])
            if state["chase"] >= 15:
                return source("boards.draughts.king_chase_limit_reached")
        elif board.count(color) < 3:
            state["chase"] = 0
        road = [board[i] for i in LONG_DIAGONAL if board[i] != "."]
        if total == 4 and road == [enemy]:
            state["road"] += int(side != state["turn"])
            if state["road"] >= 5 and not _must_take(reply):
                return source("boards.draughts.lone_king_on_the_long")
        else:
            state["road"] = 0
    return ""


def _play(state: State, player: int, action: str, *, giveaway: bool) -> None:
    check_turn(state, player, action)
    selected = state["selected"]
    moves = _moves(state)
    if not selected:
        if action not in {"s" + square(i) for i in moves}:
            if _must_take(moves):
                raise Invalid(source("boards.draughts.choose_a_piece_that_can"))
            raise Invalid(source("boards.draughts.choose_one_of_your_pieces"))
        state["selected"] = action[1:]
        return
    if action == "cancel" and not state["taken"]:
        state["selected"] = ""
        return

    origin = NAMES[selected]
    if action not in {"m" + selected + square(i) for i in moves[origin]}:
        raise Invalid(source("boards.draughts.tap_for_this_piece"))
    target = NAMES[action[3:]]
    enemy = moves[origin][target]
    board = state["board"]
    if not state["seen"] and not state["taken"]:
        state["seen"][_signature(state)] = 1
    king = board[origin].isupper()
    promotion = not king and target // 8 == (0, 7)[player]
    # In pool the man stays a man throughout the jump sequence. It can
    # jump backwards off the last rank, in which case it never promotes.
    crown_now = promotion and _colors(state) == "wb"
    board[target] = board[origin].upper() if crown_now else board[origin]
    board[origin] = "."
    if not state["taken"]:
        state["last"] = selected
    state["last"] += ("×" if enemy is not None else "–") + square(target)
    if enemy is not None:
        state["taken"].append(enemy)
        state["selected"] = square(target)
        if _moves(state):
            return
        for index in state["taken"]:
            board[index] = "."
    if promotion:
        board[target] = board[target].upper()

    state.update(turn=1 - player, taken=[], selected="")
    reply = _moves(state)
    if not reply:
        blocked = _colors(state)[1 - player]
        side = compose("boards_draughts.play") if blocked == "w" else compose("boards_draughts.play_2")
        reason = (
            compose("boards_draughts.play_line").format(side=side)
            if blocked in "".join(board).lower()
            else compose("boards_draughts.play_line_2").format(side=side)
        )
        state.update(result=1 - player if giveaway else player, reason=reason)
    elif reason := _draw(state, giveaway, king, enemy is not None, promotion, reply):
        state.update(result=2, reason=reason)


def _regular(state: State, player: int, action: str) -> None:
    _play(state, player, action, giveaway=False)


def _giveaway(state: State, player: int, action: str) -> None:
    _play(state, player, action, giveaway=True)


_RULES = compose("boards_draughts.rules")

DRAUGHTS = Game(
    "draughts",
    source("games.boards.draughts.title"),
    "⚪",
    "board",
    source("games.boards.draughts.summary"),
    compose("boards_draughts.draughts") + _RULES,
    _new,
    _view,
    _regular,
)
GIVEAWAY = Game(
    "giveaway",
    source("games.boards.giveaway.title"),
    "🎁",
    "board",
    source("games.boards.giveaway.summary"),
    compose("boards_draughts.giveaway") + _RULES,
    _new,
    partial(_view, giveaway=True),
    _giveaway,
)

POOL = Game(
    "pool",
    source("games.boards.pool.title"),
    "🔘",
    "board",
    source("games.boards.pool.summary"),
    source("games.boards.pool.rules"),
    _pool_new,
    _view,
    _regular,
)
