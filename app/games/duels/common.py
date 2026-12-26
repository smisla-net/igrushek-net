"""Validation and public/private separation shared by the short duels."""

from app.model import Invalid, Rows, State, View

SEAT = ("①", "②")


def check(state: State, player: int, *, on_turn: bool = True) -> None:
    if type(player) is not int or player not in (0, 1):
        raise Invalid("Сначала присоединитесь к партии.")
    if "result" in state:
        raise Invalid("Партия уже завершена.")
    if on_turn and state.get("turn", player) != player:
        raise Invalid("Сейчас ход соперника.")


def winner(a: int, b: int) -> int:
    return 0 if a > b else 1 if b > a else 2


def scores(state: State) -> str:
    a, b = state["scores"]
    return f"① {a}  ·  ② {b}"


def reject() -> None:
    raise Invalid("Выберите доступную кнопку на поле.")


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
        raise Invalid("Выбор уже принят. Ждём второго игрока.")


def submit(state: State, player: int, choice: str | int) -> list | None:
    """Call only after available() and validation. The first vote is never rendered."""
    state["pending"][player] = choice
    if None in state["pending"]:
        return None
    both = state["pending"]
    state["pending"] = [None, None]
    state["rounds"] += 1
    return both


def prompt(state: State, instruction: str) -> str:
    if "result" in state:
        return ""
    if all(v is None for v in state["pending"]):
        return instruction
    return f"Ждём игрока {SEAT[state['pending'].index(None)]}."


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
    intro = f"Раунд {current} из {limit}"
    status = "\n".join(filter(None, (intro, state["last"], prompt(state, instruction))))
    stats = list(lines or [intro])
    if not done and any(v is not None for v in state["pending"]):
        stats.append(prompt(state, ""))
    return View(status, [] if done else rows, grid or [], stats)
