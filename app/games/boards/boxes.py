"""Nine squares on a lattice of four by four dots."""

from app.model import Game, Invalid, State, View

from .common import SIDES, by_score, check_turn, end_note, rows_of

# Even rows hold horizontal edges, odd rows vertical ones. Keys include orientation
# so adjacent boxes share exactly one action, regardless of which closes first.
EDGES = {14 * r + 2 * c + 1: f"h{r}{c}" for r in range(4) for c in range(3)} | {
    14 * r + 2 * c + 7: f"v{r}{c}" for r in range(3) for c in range(4)
}
CENTERS = [14 * r + 2 * c + 8 for r in range(3) for c in range(3)]
BORDERS = [{EDGES[i + offset] for offset in (-7, -1, 1, 7)} for i in CENTERS]


def _new() -> State:
    return {"turn": 0, "edges": [], "owners": [-1] * 9, "claimed": 0}


def _view(state: State) -> View:
    owners = state["owners"]
    grid = [""] * 49
    actions = ["-"] * 49
    for r in range(4):
        for c in range(4):
            grid[14 * r + 2 * c] = "•"
    for i, edge in EDGES.items():
        if edge in state["edges"]:
            grid[i] = "━" if edge[0] == "h" else "┃"
        else:
            grid[i] = "+"
            actions[i] = edge
    for i, owner in zip(CENTERS, owners):
        if owner != -1:
            grid[i] = SIDES[owner]

    score = f"① {owners.count(0)}   ② {owners.count(1)}"
    if "result" in state:
        note = end_note(state, "Все квадраты заняты")
        return View(note, grid=rows_of(grid, 7), lines=[score, note])
    status = "Нажми «+» между точками. Закрой больше квадратов, чем соперник."
    if not state["edges"]:
        status += "\nПоследняя сторона приносит очко и ещё один ход."
    if state["claimed"]:
        note = "Два квадрата" if state["claimed"] == 2 else "Квадрат закрыт"
        status = f"{note} · +{state['claimed']}! Ходи ещё раз, нажми «+»."
    buttons = [
        (cell or "·", "-") if action == "-" else ("+", action) for cell, action in zip(grid, actions)
    ]
    return View(
        status,
        rows_of(buttons, 7),
        rows_of(grid, 7),
        [score, f"Осталось линий · {len(EDGES) - len(state['edges'])}"],
    )


def _play(state: State, player: int, action: str) -> None:
    check_turn(state, player, action)
    edges = state["edges"]
    if action not in EDGES.values() or action in edges:
        raise Invalid("Выбери «+» между точками.")
    edges.append(action)
    owners = state["owners"]
    state["claimed"] = 0
    for index, borders in enumerate(BORDERS):
        if owners[index] == -1 and borders.issubset(edges):
            owners[index] = player
            state["claimed"] += 1
    if -1 not in owners:
        state["result"] = by_score(owners.count(0), owners.count(1))
    elif not state["claimed"]:
        state["turn"] = 1 - player


BOXES = Game(
    "boxes",
    "Точки и квадраты",
    "✏️",
    "board",
    "Соедини две точки. Замкнёшь квадрат, ходишь снова.",
    "Нажми «+» между точками, чтобы провести линию. Замкни квадрат и ходи снова. "
    "Одной линией можно закрыть два квадрата. Побеждает тот, кто закрыл больше квадратов.",
    _new,
    _view,
    _play,
)
