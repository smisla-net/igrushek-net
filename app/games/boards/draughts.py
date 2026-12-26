"""Russian, giveaway and pool draughts. One callback selects one leg of a capture."""

from app.model import Game, Invalid, State, View

from .common import (
    DIAGONALS,
    SIDES,
    check_turn,
    end_note,
    highlight,
    outcome,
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


def _view(state: State) -> View:
    board, player, selected = state["board"], state["turn"], state["selected"]
    cells = ["×" if i in state["taken"] else PIECES[p] for i, p in enumerate(board)]
    colors = _colors(state)
    counts = [
        sum(p.lower() == color and i not in state["taken"] for i, p in enumerate(board))
        for color in colors
    ]
    lines = [f"① {PIECES[colors[0]]} {counts[0]}    ② {PIECES[colors[1]]} {counts[1]}"]
    if state["last"]:
        lines.append(state["last"])
    if "result" in state:
        status = f"{outcome(state)} · {end_note(state)}"
        return View(status, grid=rows_of(cells), lines=[*lines, end_note(state)], coords="chess")

    moves = _moves(state)
    forced = _must_take(moves)
    choices = {square(i) for i in (moves[NAMES[selected]] if selected else moves)}
    rows = piece_keyboard(cells, selected, choices, can_cancel=not state["taken"])
    if state["taken"]:
        prompt = f"Продолжайте бой с {selected} на 🟢"
    elif selected:
        prompt = f"С {selected} на 🟢"
    else:
        prompt = "Выберите шашку"
    if forced and not state["taken"]:
        prompt = "Взятие обязательно. " + prompt
    lines.append(prompt)
    return View(
        f"Ход {SIDES[player]} · {prompt}",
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
            return "Одинокая дамка продержалась 13 ходов"
        if [board[i] for i in LONG_DIAGONAL if board[i] != "."] == [lone]:
            state["road"] += int(moved != lone)
            if state["road"] >= 5:
                return "Пять ходов на большой дороге"
        else:
            state["road"] = 0
    if state["stable"] >= 60:
        return "30 ходов без взятий и превращений"
    return ""


def _draw(state: State, giveaway: bool, king: bool, capture: bool, promotion: bool, reply: Moves) -> str:
    # Counters tick only after a whole move. Keys include the next side to play.
    if capture or not king:
        state["seen"].clear()
    key = _signature(state)
    seen = state["seen"]
    seen[key] = seen.get(key, 0) + 1
    if seen[key] >= 3:
        return "Троекратное повторение"
    if _colors(state) == "bw":
        return _pool_draw(state, capture or promotion)

    board = state["board"]
    total = 64 - board.count(".")
    state["quiet"] = state["quiet"] + 1 if king and not capture else 0
    limit = 25 if not giveaway and total in (6, 7) else 15
    if state["quiet"] >= 2 * limit:
        return f"{limit} ходов одними дамками"
    if giveaway:
        return ""

    state["stable"] = 0 if capture or promotion else state["stable"] + 1
    if total <= 7 and "W" in board and "B" in board:
        limit = 5 if total <= 3 else 30 if total <= 5 else 60
        if state["stable"] >= 2 * limit:
            return f"{limit} ходов без изменения сил"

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
                return "Лимит преследования дамки"
        elif board.count(color) < 3:
            state["chase"] = 0
        road = [board[i] for i in LONG_DIAGONAL if board[i] != "."]
        if total == 4 and road == [enemy]:
            state["road"] += int(side != state["turn"])
            if state["road"] >= 5 and not _must_take(reply):
                return "Одинокая дамка на большой дороге"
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
                raise Invalid("Нужно выбрать шашку, которая может бить.")
            raise Invalid("Выберите свою шашку, у которой есть ход.")
        state["selected"] = action[1:]
        return
    if action == "cancel" and not state["taken"]:
        state["selected"] = ""
        return

    origin = NAMES[selected]
    if action not in {"m" + selected + square(i) for i in moves[origin]}:
        raise Invalid("Выберите зелёное поле для этой шашки.")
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
        reason = (
            "Шашки закончились"
            if _colors(state)[1 - player] not in "".join(board).lower()
            else "Нет ходов"
        )
        state.update(result=1 - player if giveaway else player, reason=reason)
    elif reason := _draw(state, giveaway, king, enemy is not None, promotion, reply):
        state.update(result=2, reason=reason)


def _regular(state: State, player: int, action: str) -> None:
    _play(state, player, action, giveaway=False)


def _giveaway(state: State, player: int, action: str) -> None:
    _play(state, player, action, giveaway=True)


_RULES = (
    "① ⚪ снизу, ② ⚫ сверху. Нажмите шашку и 🟢. Простая ходит по диагонали на клетку вперёд, "
    "бьёт и назад. Дамка ходит и бьёт на любое расстояние. Бить обязательно, направление выбираете "
    "сами. На последнем ряду шашка сразу становится дамкой, даже в серии. Продолжайте бой до конца. "
    "Побитые снимаются после серии. "
)

DRAUGHTS = Game(
    "draughts",
    "Русские шашки",
    "⚪",
    "board",
    "Заберите все шашки соперника или заприте их.",
    _RULES
    + "Кто остался без ходов, проиграл. Ничья при третьем повторении или по лимиту ходов в окончании.",
    _new,
    _view,
    _regular,
)
GIVEAWAY = Game(
    "giveaway",
    "Поддавки",
    "🎁",
    "board",
    "Отдайте все шашки или лишитесь ходов раньше соперника.",
    _RULES + "Кто остался без ходов, победил. Ничья при третьем повторении или после 15 ходов "
    "обоих игроков одними дамками без взятий.",
    _new,
    _view,
    _giveaway,
)

POOL = Game(
    "pool",
    "Пул-шашки",
    "⚫",
    "board",
    "Чёрные начинают. Простая становится дамкой лишь в конце хода.",
    "① ⚫ снизу, ② ⚪ сверху. Выберите шашку и 🟢. Простая идёт по диагонали вперёд, бьёт и назад. "
    "Дамка ходит и бьёт на расстоянии. Бить обязательно до конца, путь выбираете сами. "
    "Простая становится дамкой, только если закончила ход на дальнем ряду. Без ходов проигрыш. "
    "Ничья при третьем повторе или 30 ходах без взятий и превращений. Против трёх дамок одной "
    "нужно продержаться 13 ходов, на большой диагонали — 5 ходов соперника.",
    _pool_new,
    _view,
    _regular,
)
