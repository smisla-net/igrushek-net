"""Shared markers by default. Optional private predictions never affect public cells."""

from app.locales.resources import compose, source
from app.model import Game, Invalid, State, View

from .field import RNG, SEAT, active, address, choose, grid, nearby, private, require_seat, winner

SIZE = 6
COUNT = 6
ALL = set(range(SIZE * SIZE))
NEIGHBORS = [nearby(i, SIZE) for i in range(SIZE * SIZE)]
BLANK = "\u2800"  # Telegram needs a nonempty label even on revealed zeroes.
PRIVATE_RULES = source("tactics.private_rules")


def new() -> State:
    return {
        "turn": 0,
        "open": [],
        "mines": [],
        "scores": [0, 0],
        "log": source("tactics.mines.the_first_move_is_safe"),
        "flags": [],
        "flag_mode": False,
    }


def _reveal(pos: int, mines: set[int], opened: set[int], flags: set[int]) -> None:
    """Flood blank components and their numeric border, preserving marked cells."""
    queue = [pos]
    while queue:
        cell = queue.pop()
        if cell in opened or cell in flags:
            continue
        opened.add(cell)
        if cell not in mines and NEIGHBORS[cell].isdisjoint(mines):
            queue.extend(NEIGHBORS[cell] - opened)


def flag_limit(opened: int) -> int:
    # One cell must remain playable, even when every flag is a bad guess.
    return min(COUNT, len(ALL) - opened - 1)


def is_private(s: State) -> bool:
    return "private_flags" in s or "flag_bonus" in s


def _can_switch(s: State) -> bool:
    return bool(
        s.get("allow_private")
        and not s.get("_practice")
        and not (s["open"] or s.get("flags") or s.get("flag_mode") or is_private(s))
    )


def _can_predict(s: State) -> bool:
    # Never make a public button depend on which squares one player marked.
    return bool(s["open"]) and not s.get("flag_used") and len(s["private_flags"][s["turn"]]) < COUNT


def _predict(s: State, player: int, pos: int) -> None:
    if not _can_predict(s):
        raise Invalid(source("tactics.mines.one_prediction_per_turn_up"))
    guesses = s["private_flags"][player]
    if pos in guesses:
        raise Invalid(source("tactics.mines.you_already_marked_that_square"))
    guesses.append(pos)
    s.update(flag_mode=False, flag_used=True)


def _finish(s: State, mines: set[int]) -> None:
    if is_private(s):
        # No running score change or cell-by-cell reveal, even at the end.
        bonus = [sum(1 if pos in mines else -1 for pos in guesses) for guesses in s.pop("private_flags")]
        s["flag_bonus"] = bonus
        for seat, score in enumerate(bonus):
            s["scores"][seat] += score
        s["log"] += compose("tactics_mines.finish_line").format(value1=bonus[0], value2=bonus[1])
    s["result"] = winner(s["scores"])


def play(s: State, player: int, action: str) -> None:
    active(s, player)
    opened = set(s["open"])
    flags = list(s.get("flags", ()))
    marking = s.get("flag_mode", False)
    if action == "private":
        if not _can_switch(s):
            raise Invalid(source("tactics.mines.choose_private_flags_before_the"))
        s["private_flags"] = [[], []]
        return
    if action == "flag" and not marking:
        if is_private(s) and not _can_predict(s):
            raise Invalid(source("tactics.mines.you_cant_predict_now_open"))
        s["flag_mode"] = True
        return
    if action == "cancel" and marking:
        s["flag_mode"] = False
        return
    pos = choose(action, ALL - opened)
    if marking:
        if is_private(s):
            _predict(s, player, pos)
            return
        if pos in flags:
            flags.remove(pos)
        elif len(flags) < flag_limit(len(opened)):
            flags.append(pos)
        else:
            raise Invalid(source("tactics.mines.remove_a_flag_first"))
        s.update(flags=flags, flag_mode=False)
        return
    if pos in flags:
        raise Invalid(source("tactics.mines.flagged_tap_flag_then_this"))
    if not opened:
        s["mines"] = RNG.sample(sorted(ALL - {pos}), COUNT)
    mines = set(s["mines"])
    before = len(opened)
    _reveal(pos, mines, opened, set(flags))
    s["open"] = sorted(opened)
    s.pop("flag_used", None)
    boom = pos in mines
    s["scores"][player] += -2 if boom else 1
    # Public receipt, independent of coordinate labels and private forecasts.
    s["last_open"] = {"seat": player, "pos": pos, "safe": 0 if boom else len(opened) - before}
    result = source("tactics.mines.mine_2") if boom else source("tactics.mines.safe_1_for_the_move")
    if len(opened) - before > 1:
        result = compose("tactics_mines.play_line").format(value1=len(opened) - before)
    s["log"] = f"{SEAT[player]} {address(pos, SIZE)} · {result}."
    if not (ALL - mines - opened) or not (mines - opened):
        _finish(s, mines)
    else:
        if len(flags) > flag_limit(len(opened)):
            # Opening the last unmarked square can leave only flags. Release
            # the oldest one by insertion order, without testing what is under it.
            released = flags.pop(0)
            s["flags"] = flags
            s["log"] += compose("tactics_mines.play_line_2").format(value1=address(released, SIZE))
        s["turn"] = 1 - player


def _prediction_controls(s: State, rows: list) -> str:
    if s["flag_mode"]:
        rows.append(
            [
                (compose("tactics_mines.prediction_controls"), "cancel"),
                (compose("tactics_mines.prediction_controls_2"), "?flags"),
            ]
        )
        return compose("tactics_mines.prediction_controls_3")
    options = [(compose("tactics_mines.prediction_controls_2"), "?flags")]
    if _can_predict(s):
        options.insert(0, (compose("tactics_mines.prediction_controls_4"), "flag"))
    rows.append(options)
    if not s["open"]:
        task = source("tactics.mines.open_a_dot_score_1")
    else:
        task = source("tactics.mines.open_a_dot_tap_a")
        if _can_predict(s):
            task += compose("tactics_mines.prediction_controls_5")
    return compose("tactics_mines.prediction_controls_line").format(value1=s["log"], task=task)


def secret(s: State, player: int, action: str) -> str:
    private(player, action, "?flags")
    if "result" in s or not is_private(s):
        raise Invalid(source("tactics.mines.private_flags_arent_available_in"))
    forecasts = s["private_flags"][player]
    # Only show results on tiles already opened by either player.
    marks = []
    for pos in forecasts:
        cell = address(pos, SIZE)
        if pos in s["open"]:
            cell += "✓" if pos in s["mines"] else "×"
        marks.append(cell)
    spots = "  ".join(marks) if marks else source("tactics.mines.no_predictions_yet")
    return compose("tactics_mines.secret_line").format(value1=len(forecasts), COUNT=COUNT, spots=spots)


def view(s: State) -> View:
    opened = set(s["open"])
    mines = set(s["mines"])
    flags = set(s.get("flags", ()))
    marking = s.get("flag_mode", False)
    done = "result" in s
    limit = flag_limit(len(opened))
    full = len(flags) >= limit
    cells = ["🚩" if i in flags else "·" for i in range(SIZE * SIZE)]
    for pos in ALL if done else opened:
        if pos in mines:
            cells[pos] = "💥" if pos in opened else "💣"
        else:
            n = len(mines & NEIGHBORS[pos])
            cells[pos] = str(n) if n else ""
    rows = []
    status = s["log"].replace(" — ", " · ")
    lines = [
        compose("tactics_mines.view_line").format(value1=s["scores"][0], value2=s["scores"][1]),
        compose("tactics_mines.view_line_2").format(value1=len(opened & mines), COUNT=COUNT)
        if done
        else compose("tactics_mines.view_line_3").format(value1=COUNT - len(opened & mines)),
        compose("tactics_mines.view_line_4").format(value1=len(opened - mines), value2=len(ALL) - COUNT),
    ]
    if done:
        status += compose("tactics_mines.view_line_5").format(
            value1=s["scores"][0], value2=s["scores"][1]
        )
    else:
        available = ALL - opened - flags
        if marking and not is_private(s):
            available = flags if full else ALL - opened
        buttons = [(cell or BLANK, f"c{i}" if i in available else "-") for i, cell in enumerate(cells)]
        rows = [buttons[i : i + SIZE] for i in range(0, len(buttons), SIZE)]
        if is_private(s):
            status = _prediction_controls(s, rows)
            lines.insert(0, compose("tactics_mines.view") if marking else compose("tactics_mines.view_2"))
        elif marking:
            rows.append([(compose("tactics_mines.prediction_controls"), "cancel")])
            lines.insert(0, compose("tactics_mines.view_3"))
            status = compose("tactics_mines.view_4") if full else compose("tactics_mines.view_5")
            status += compose("tactics_mines.view_6")
        else:
            rows.append([(compose("tactics_mines.view_7"), "flag")])
            if _can_switch(s):
                rows[-1].append((compose("tactics_mines.view_2"), "private"))
            lines.append(compose("tactics_mines.view_line_6").format(value1=len(flags), limit=limit))
            if opened:
                status += compose("tactics_mines.view_8")
            else:
                status += compose("tactics_mines.view_9")
            status += compose("tactics_mines.view_10") if full else compose("tactics_mines.view_11")
            if _can_switch(s):
                status += compose("tactics_mines.view_12")
    return View(status, rows, grid(cells, SIZE), lines, coords="ru")


def explain(s: State, pos: int, player: int | None = None) -> str:
    """Base deductions on public cells. An authenticated seat can test their own hypotheses."""
    if pos not in ALL or "result" in s:
        raise Invalid(source("tactics.mines.the_board_changed_choose_a"))
    if player is not None:
        require_seat(player)
    visible = [cell for row in view(s).grid for cell in row]
    name = address(pos, SIZE)
    cell = visible[pos]
    if cell == "🚩":
        return compose("tactics_mines.explain_line").format(name=name)
    if cell == "·":
        if s.get("flag_mode") and not is_private(s) and len(s["flags"]) >= flag_limit(len(s["open"])):
            return compose("tactics_mines.explain")
        return compose("tactics_mines.explain_line_2").format(name=name)
    if cell == "💥":
        return compose("tactics_mines.explain_line_3").format(name=name)
    if not cell:
        return compose("tactics_mines.explain_line_4").format(name=name)
    neighbors = sorted(NEIGHBORS[pos])
    covered = [i for i in neighbors if visible[i] in ("·", "🚩")]
    hidden = [address(i, SIZE) for i in covered]
    marks = s.get("flags", ())
    if is_private(s) and player is not None:
        marks = s["private_flags"][player]
    marked = [address(i, SIZE) for i in covered if i in marks]
    exploded = sum(visible[i] == "💥" for i in neighbors)
    lines = [compose("tactics_mines.explain_line_5").format(name=name, cell=cell)]
    if exploded:
        lines.append(compose("tactics_mines.explain_line_6").format(exploded=exploded))
    if hidden:
        lines.append(source("tactics.mines.covered") + ", ".join(hidden))
        left = int(cell) - exploded
        if marked and (player is not None or 0 < left < len(hidden)):
            lines.append("🚩 " + ", ".join(marked))
        if not left:
            lines.append(source("tactics.mines.these_are_safe"))
        elif left == len(hidden):
            lines.append(
                source("tactics.mines.all_of_them_are_mines")
                if left > 1
                else source("tactics.mines.this_square_is_mined")
            )
        elif len(marked) > left:
            lines.append(compose("tactics_mines.explain_line_7").format(left=left))
        elif marked:
            remaining = left - len(marked)
            effect = (
                compose("tactics_mines.explain_line_8").format(remaining=remaining)
                if remaining
                else compose("tactics_mines.explain_2")
            )
            lines.append(compose("tactics_mines.explain_line_9").format(left=left, effect=effect))
        else:
            lines.append(compose("tactics_mines.explain_line_10").format(left=left))
    else:
        lines.append(source("tactics.mines.all_adjacent_squares_are_open"))
    return "\n\n".join(lines)


GAME = Game(
    "mines",
    source("games.tactics.mines.title"),
    "💣",
    "board",
    source("games.tactics.mines.summary"),
    source("games.tactics.mines.rules"),
    new,
    view,
    play,
    secret,
)
