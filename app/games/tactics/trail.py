"""Two treasure hunts. Only the hider learns whether the lie is still available."""

from app.locales.resources import compose, source
from app.model import Game, Invalid, State, View

from .field import DIRECTIONS, SEAT, active, address, choose, grid, keyboard, private, steps, winner

SIZE = 5
CENTER = 12
BUDGET = 5
SPOTS = [pos for pos in range(SIZE * SIZE) if pos != CENTER]


def _round(owner: int) -> State:
    return {
        "owner": owner,
        "turn": owner,
        "phase": "hide",
        "path": [CENTER],
        "clues": [],
        "treasure": None,
        "lied": False,
    }


def new() -> State:
    return {**_round(0), "scores": [None, None], "log": ""}


def _distance(pos: int, target: int) -> int:
    return abs(pos // SIZE - target // SIZE) + abs(pos % SIZE - target % SIZE)


def _warmer(s: State) -> bool:
    prev, pos = s["path"][-2:]
    return _distance(pos, s["treasure"]) < _distance(prev, s["treasure"])


def _clue(warm: bool) -> str:
    return source("tactics.trail.warmer") if warm else source("tactics.trail.colder")


def _step(start: int, end: int) -> str:
    return f"{address(start, SIZE)} → {address(end, SIZE)}"


def _end_round(s: State, found: bool) -> None:
    moves = len(s["path"]) - 1
    seeker = 1 - s["owner"]
    # Positive scores rank finds by speed, negative scores rank misses by distance.
    distance = _distance(s["path"][-1], s["treasure"])
    s["scores"][seeker] = BUDGET + 1 - moves if found else -distance
    cell = address(s["treasure"], SIZE)
    s["log"] = (
        compose("tactics_trail.end_round_line").format(
            value1=SEAT[seeker], cell=cell, value3=_score(s["scores"][seeker])
        )
        if found
        else compose("tactics_trail.end_round_line_2").format(cell=cell, distance=distance)
    )
    if s["owner"] == 0:
        s.update(_round(1))
    else:
        s["phase"] = "done"
        s["result"] = winner(s["scores"])


def play(s: State, player: int, action: str) -> None:
    active(s, player)
    if s["phase"] == "hide":
        target = choose(action, SPOTS)
        prefix = compose("tactics_trail.play_line").format(value1=s["log"]) if s["owner"] else ""
        s.update(
            treasure=target,
            phase="walk",
            turn=1 - player,
            log=prefix + source("tactics.trail.the_treasure_is_hidden"),
        )
        return
    if s["phase"] == "walk":
        step = steps(s["path"][-1], SIZE).get(action)
        if step is None:
            raise Invalid(source("tactics.trail.move_one_square_horizontally_or"))
        s["path"].append(step)
        if step == s["treasure"] or len(s["path"]) == BUDGET + 1:
            _end_round(s, step == s["treasure"])
        else:
            s.update(phase="hint", turn=s["owner"])
        return
    if action not in ("truth", "lie"):
        raise Invalid(source("tactics.trail.choose_a_clue"))
    if action == "lie" and s["lied"]:
        raise Invalid(source("tactics.trail.youve_used_your_lie_this"))
    warm = _warmer(s) != (action == "lie")
    s["clues"].append(warm)
    if action == "lie":
        s["lied"] = True
    s.update(log=_clue(warm).capitalize() + "!", phase="walk", turn=1 - player)


def secret(s: State, player: int, action: str) -> str:
    private(player, action, "?clue")
    if s["treasure"] is None:
        return source("tactics.trail.hide_the_treasure_anywhere_except")
    if s["owner"] == player:
        target = address(s["treasure"], SIZE)
        info = compose("tactics_trail.secret_line").format(target=target)
        if len(s["path"]) < BUDGET or s["phase"] == "hint":
            info += compose("tactics_trail.secret") if s["lied"] else compose("tactics_trail.secret_2")
        if s["phase"] == "hint":
            info += compose("tactics_trail.secret_line_2").format(value1=_clue(_warmer(s)))
        return info
    trail = [
        f"{_step(start, end)} · {_clue(warm)}"
        for start, end, warm in zip(s["path"], s["path"][1:], s["clues"], strict=False)
    ]
    return "\n".join(
        [source("tactics.trail.start_at_3"), *trail, source("tactics.trail.one_clue_may_be_false")]
    )


def _score(value: int | None) -> str:
    if value is None:
        return "·"
    if value <= 0:
        return (
            compose("tactics_trail.score_line").format(value1=-value)
            if value
            else source("tactics.fleet.miss")
        )
    count = BUDGET + 1 - value
    return compose("tactics_trail.score_line_2").format(count=count) + (
        compose("tactics_trail.score")
        if count == 1
        else compose("tactics_trail.score_2")
        if count < 5
        else compose("tactics_trail.score_3")
    )


def view(s: State) -> View:
    pos = s["path"][-1]
    cells = [""] * (SIZE * SIZE)
    for old, warm in zip(s["path"][1:], s["clues"], strict=False):
        cells[old] = "🔥" if warm else "❄️"
    cells[pos] = "🧭"
    rows = []
    if s["phase"] == "hide":
        for spot in SPOTS:
            cells[spot] = "·"
        rows = keyboard(cells, SIZE, SPOTS)
        intro = (
            s["log"] + compose("tactics_trail.view")
            if s["log"]
            else source("tactics.trail.hide_the_treasure_first")
        )
        status = compose("tactics_trail.view_line").format(intro=intro)
    elif s["phase"] == "walk":
        rows = [
            [(f"{DIRECTIONS[key]} {address(cell, SIZE)}", key) for key, cell in steps(pos, SIZE).items()]
        ]
        clue = s["log"]
        if s["clues"]:
            warm = s["clues"][-1]
            icon = "🔥" if warm else "❄️"
            clue = f"{_step(*s['path'][-2:])} · {icon} {_clue(warm)}"
        last = len(s["path"]) == BUDGET
        status = compose("tactics_trail.view_line_2").format(
            clue=clue,
            value2=compose("tactics_trail.last_step") if last else "",
            value3=address(pos, SIZE),
        )
    elif s["phase"] == "hint":
        # Keep both buttons after a lie. Only a private alert can reveal a spent lie.
        status = compose("tactics_trail.view_line_3").format(value1=_step(*s["path"][-2:]))
        rows = [[(source("tactics.trail.tell_the_truth"), "truth"), (source("tactics.trail.lie"), "lie")]]
    else:
        status = s["log"]
        cells[s["treasure"]] = "🏆"
    if s["phase"] in ("walk", "hint"):
        rows.append([(compose("tactics_trail.view_2"), "?clue")])
    return View(
        status,
        rows,
        grid(cells, SIZE),
        [
            compose("tactics_trail.view_line_4").format(value1=s["owner"] + 1, value2=address(pos, SIZE)),
            compose("tactics_trail.view_line_5").format(value1=len(s["path"]) - 1, BUDGET=BUDGET),
            compose("tactics_trail.view_line_6").format(
                value1=_score(s["scores"][0]), value2=_score(s["scores"][1])
            ),
        ],
        coords="ru",
    )


GAME = Game(
    "trail",
    source("games.tactics.trail.title"),
    "🧭",
    "duel",
    source("games.tactics.trail.summary"),
    source("games.tactics.trail.rules"),
    new,
    view,
    play,
    secret,
)
