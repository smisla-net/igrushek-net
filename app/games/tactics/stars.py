"""Alternating horizontal and vertical pulses. Every generated puzzle is solvable."""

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
    s["log"] = f"{SEAT[player]} · импульс в {address(pos, SIZE)}."
    if s["board"] == FULL:
        s["result"] = 3
        s["log"] += " Все 16 звёзд зажжены!"
    elif s["moves"] >= LIMIT:
        s["result"] = 4
        s["log"] += f" Энергия закончилась. Не зажжено звёзд · {N - s['board'].bit_count()}."
    else:
        s["turn"] = 1 - player


def view(s: State) -> View:
    done = "result" in s
    turn = s["turn"]
    cells = ["⭐" if s["board"] & (1 << pos) else "·" for pos in range(N)]
    rows = [[(cells[i], f"c{i}") for i in range(offset, offset + SIZE)] for offset in range(0, N, SIZE)]
    status = s["log"]
    if not done:
        neighbors = "слева и справа" if turn == 0 else "сверху и снизу"
        status += (
            "\n⭐ Нажми звезду или точку. Зажгите все 16 за 8 ходов!\n"
            f"В этой клетке и у соседей {neighbors} точки загорятся, а звёзды погаснут."
        )
    return View(
        status.strip(),
        [] if done else rows,
        grid(cells, SIZE),
        [
            f"Зажгли {s['board'].bit_count()} из {N}",
            f"Осталось ходов {LIMIT - s['moves']}",
            "①  ↔    ②  ↕",
        ],
        coords="ru",
    )


GAME = Game(
    "stars",
    "Созвездия",
    "🌌",
    "coop",
    "Один меняет звёзды по горизонтали, второй по вертикали.",
    "Зажгите все 16 звёзд за 8 ходов. Нажимайте по очереди на любую клетку. "
    "① меняет выбранную клетку и соседей слева и справа. ② меняет её и соседей сверху и снизу. "
    "В этих клетках точки загораются, звёзды гаснут. Если с одной стороны край поля, "
    "меняются только две клетки. "
    "Обсуждайте ходы вместе.",
    new,
    view,
    play,
)
