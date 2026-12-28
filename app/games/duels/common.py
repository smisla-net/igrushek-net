"""Validation and public/private separation shared by the short duels."""

from app.locales.resources import compose, source
from app.model import Invalid, Rows, State, View

SEAT = ("①", "②")


def check(state: State, player: int, *, on_turn: bool = True) -> None:
    if type(player) is not int or player not in (0, 1):
        raise Invalid(source("duels.all.tap_join_under_the_invitation"))
    if "result" in state:
        raise Invalid(source("duels.all.this_game_has_ended"))
    if on_turn and state.get("turn", player) != player:
        raise Invalid(source("duels.all.its_the_other_players_turn"))


def winner(a: int, b: int) -> int:
    return 0 if a > b else 1 if b > a else 2


def scores(state: State) -> str:
    a, b = state["scores"]
    return f"① {a}  ·  ② {b}"


def reject() -> None:
    raise Invalid(source("duels.all.that_move_is_unavailable_try"))


def numbered(action: str, allowed: range) -> int:
    """Parse a canonical decimal action. Reject signs, whitespace and Unicode digits."""
    if action not in {str(n) for n in allowed}:
        reject()
    return int(action)


def simultaneous() -> State:
    return {"rounds": 0, "pending": [None, None], "last": ""}


def available(state: State, player: int) -> None:
    check(state, player)
    if state["pending"][player] is not None:
        raise Invalid(source("duels.all.your_pick_is_locked_in"))


def submit(state: State, player: int, choice: str | int) -> list | None:
    """Call only after available() and validation. The first vote is never rendered."""
    state["pending"][player] = choice
    if None in state["pending"]:
        return None
    both = state["pending"]
    state["pending"] = [None, None]
    state["rounds"] += 1
    return both


def round_view(
    state: State,
    limit: int,
    rows: Rows,
    instruction: str,
    *,
    grid: list[list[str]] | None = None,
    lines: list[str] | None = None,
) -> View:
    done = "result" in state
    current = state["rounds"] if done else state["rounds"] + 1
    intro = compose("duels_common.round_view_line").format(current=current, limit=limit)
    final_score = (
        compose("duels_common.round_view_line_2").format(value1=scores(state))
        if done and "scores" in state
        else ""
    )
    event = state["last"]
    if event and not done:
        event = compose("duels_common.round_view_line_3").format(value1=current - 1, event=event)
    status = "\n".join(filter(None, (intro, event, final_score, "" if done else instruction)))
    stats = list(lines or [intro])
    return View(status, [] if done else rows, grid or [], stats)
