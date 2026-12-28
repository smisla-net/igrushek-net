"""Merge one pair, choose the destination, then let both columns settle."""

import random

from app.games.boards.common import SIDES, by_score, check_turn, rows_of
from app.locales.resources import compose, source
from app.model import Game, Invalid, State, View

from .common import neighbors, screen


def _new() -> State:
    # Eight pairs of mixed values. Mirroring guarantees at least four opening
    # merges, while vertical pairs offer different ways to leave the next board.
    half = [2] * 4 + [4] * 3 + [8]
    random.shuffle(half)
    board = []
    for a, b in zip(half[::2], half[1::2]):
        board.extend((a, b, b, a))
    return {"turn": 0, "board": board, "selected": -1, "scores": [0, 0], "last": ""}


def _pairs(board: list[int]) -> dict[int, list[int]]:
    pairs = {}
    for i, value in enumerate(board):
        if value:
            targets = [j for j in neighbors(i, 4) if board[j] == value]
            if targets:
                pairs[i] = targets
    return pairs


def _view(state: State) -> View:
    board = state["board"]
    selected = state["selected"] if "result" not in state else -1
    pairs = _pairs(board)
    cells = []
    buttons = []
    for i, value in enumerate(board):
        label = str(value) if value else ""
        if i == selected:
            cells.append("🟦" + label)
            buttons.append(("🔵 " + label, "-"))
        elif selected >= 0 and i in pairs[selected]:
            cells.append("🟩" + label)
            buttons.append(("🟢 " + label, f"m{selected}x{i}"))
        elif selected == -1 and i in pairs:
            cells.append("🟩" + label)
            buttons.append(("🟢 " + label, f"s{i}"))
        else:
            cells.append(label)
            buttons.append((label or "·", "-"))
    rows = rows_of(buttons, 4)
    if selected >= 0:
        rows.append([(source("boards.merge.change_number"), "cancel")])
        prompt = compose("arcade_merge.view_line").format(value1=2 * board[selected])
    else:
        prompt = compose("arcade_merge.view")
    a, b = state["scores"]
    lines = [compose("arcade_merge.view_line_2").format(a=a, b=b)]
    if selected >= 0:
        number = board[selected]
        lines.append(
            compose("arcade_merge.view_line_3").format(
                number=number, value2=2 * number, value3=len(pairs[selected])
            )
        )
    elif "result" not in state:
        lines.append(
            compose("arcade_merge.view_line_4").format(value1=sum(map(len, pairs.values())) // 2)
        )
    if state["last"]:
        lines.append(state["last"])
    return screen(state, 4, cells, rows, prompt, lines)


def _play(state: State, player: int, action: str) -> None:
    check_turn(state, player, action)
    board, selected = state["board"], state["selected"]
    pairs = _pairs(board)
    if selected < 0:
        origins = {f"s{i}": i for i in pairs}
        if action not in origins:
            raise Invalid(compose("arcade_merge.play_error"))
        state["selected"] = origins[action]
        return
    if action == "cancel":
        state["selected"] = -1
        return
    targets = {f"m{selected}x{i}": i for i in pairs[selected]}
    if action not in targets:
        raise Invalid(source("boards.merge.choose_a_matching_number_beside"))
    target = targets[action]
    points = board[target] * 2
    board[target] = points
    # Only the source column has a gap, including when the pair was vertical.
    for i in range(selected, 3, -4):
        board[i] = board[i - 4]
    board[selected % 4] = 0
    state["scores"][player] += points
    state.update(
        turn=1 - player,
        selected=-1,
        last=compose("arcade_merge.play_line").format(value1=SIDES[player], points=points),
    )
    if not _pairs(board):
        state.update(result=by_score(*state["scores"]), reason=source("boards.merge.no_pairs_left"))


MERGE = Game(
    "merge",
    source("games.boards.merge.title"),
    "➕",
    "board",
    source("games.boards.merge.summary"),
    source("games.boards.merge.rules"),
    _new,
    _view,
    _play,
)
