"""Alternating horizontal and vertical pulses. Every generated puzzle is solvable."""

from app.locales.resources import compose, source
from app.model import Game, State, View

from .field import RNG, SEAT, active, address, choose, grid

SIZE = 4
N = SIZE * SIZE
FULL = (1 << N) - 1
LIMIT = 8


def _pulse(pos: int, player: int) -> int:
    stride = (1, SIZE)[player]
    offset = pos % SIZE if player == 0 else pos // SIZE
    mask = 1 << pos
    if offset:
        mask |= 1 << (pos - stride)
    if offset + 1 < SIZE:
        mask |= 1 << (pos + stride)
    return mask


def new() -> State:
    # XOR commutes: applying the same six pulses in alternating order is a solution.
    # Reject trivial layouts where one tap flips all dark cells.
    for _ in range(12):
        board = FULL
        for player in (0, 1):
            for pos in RNG.sample(range(N), 3):
                board ^= _pulse(pos, player)
        if 4 <= board.bit_count() <= 11:
            break
    else:
        board = FULL ^ _pulse(1, 0) ^ _pulse(10, 1)
    return {"turn": 0, "board": board, "moves": 0, "log": ""}


def play(s: State, player: int, action: str) -> None:
    active(s, player)
    pos = choose(action, range(N))
    s["board"] ^= _pulse(pos, player)
    s["moves"] += 1
    s["log"] = compose("tactics_stars.play_line").format(value1=SEAT[player], value2=address(pos, SIZE))
    if s["board"] == FULL:
        s["result"] = 3
        s["log"] += compose("tactics_stars.play")
    elif s["moves"] >= LIMIT:
        s["result"] = 4
        s["log"] += compose("tactics_stars.play_line_2").format(value1=N - s["board"].bit_count())
    else:
        s["turn"] = 1 - player


def view(s: State) -> View:
    done = "result" in s
    turn = s["turn"]
    cells = ["⭐" if s["board"] & (1 << pos) else "·" for pos in range(N)]
    rows = [[(cells[i], f"c{i}") for i in range(offset, offset + SIZE)] for offset in range(0, N, SIZE)]
    status = s["log"]
    if not done:
        neighbors = compose("tactics_stars.view") if turn == 0 else compose("tactics_stars.view_2")
        status += compose("tactics_stars.view_line").format(neighbors=neighbors)
    return View(
        status.strip(),
        [] if done else rows,
        grid(cells, SIZE),
        [
            compose("tactics_stars.view_line_2").format(value1=s["board"].bit_count(), N=N),
            compose("tactics_stars.view_line_3").format(value1=LIMIT - s["moves"]),
            "①  ↔    ②  ↕",
        ],
        coords="ru",
    )


GAME = Game(
    "stars",
    source("games.tactics.stars.title"),
    "🌌",
    "coop",
    source("games.tactics.stars.summary"),
    source("games.tactics.stars.rules"),
    new,
    view,
    play,
)
