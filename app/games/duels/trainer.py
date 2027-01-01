"""Training seat ② uses its own hand and observations available to both players.

The caller shuffles the buttons. Prefer a promising move and keep alternatives
for the standard action validator. Equal candidates remain in shuffled order.
"""

from collections import Counter
from functools import lru_cache
from itertools import permutations

from app.model import State

from .extra import _PRIZES, balloon_value
from .puzzles import _DIGITS, _feedback, _nim_limit, _nim_moves
from .table import _value


@lru_cache(maxsize=512)
def _nim_can_win(piles: tuple[int, ...], limit: int) -> bool:
    """The last taker loses. Sorting the rows leaves only 286 new board shapes."""
    if not any(piles):
        return True
    for i, size in enumerate(piles):
        for take in range(1, min(limit, size) + 1):
            child = (*piles[:i], size - take, *piles[i + 1 :])
            if not _nim_can_win(tuple(sorted(child)), limit):
                return True
    return False


def _nim(s: State, options: list[str]) -> str | None:
    moves = _nim_moves(s)
    fallback = None
    for action in options:
        if action not in moves:
            continue
        fallback = fallback or action
        row, take = moves[action]
        piles = s["piles"].copy()
        piles[row] -= take
        if not _nim_can_win(tuple(sorted(piles)), _nim_limit(s)):
            return action
    return fallback


def _pairs(s: State, options: list[str]) -> str | None:
    seen = dict(s.get("seen", []))
    if len(s["open"]) == 1:
        first = seen.get(s["open"][0])
        for a in options:
            if first and seen.get(int(a)) == first:
                return a
    else:
        known = Counter(seen[int(a)] for a in options if int(a) in seen)
        for a in options:
            if known[seen.get(int(a))] == 2:
                return a
    return next((a for a in options if int(a) not in seen), None)


def _cipher(s: State, options: list[str]) -> str | None:
    # Never read the code. Match previously announced exact/misplaced counts.
    notes = s.get("observations", [[], []])[1]
    if not notes:
        return None
    prefix = s["draft"]
    remaining = Counter()
    for digits in permutations(_DIGITS, 3):
        attempt = "".join(digits)
        if attempt.startswith(prefix) and all(
            _feedback(attempt, old) == (exact, moved) for old, exact, moved in notes
        ):
            remaining[attempt[len(prefix)]] += 1
    return max(options, key=remaining.__getitem__)


def _bluff(s: State, options: list[str]) -> str:
    hand = Counter(s["dice"][1])
    if s["offer"]:
        amount, face = s["offer"]
        if amount - hand[face] >= 2:
            return "call"
    faces = [a for a in options if a.startswith("d")]
    if faces:
        return max(faces, key=lambda a: hand[int(a[1:])])
    counts = [a for a in options if a.startswith("n")]
    if not counts:
        return "call"
    target = max(hand.values()) + 1
    return min(counts, key=lambda a: abs(int(a[1:]) - target))


def _auction(s: State, options: list[str]) -> str:
    cash = s["cash"][1]
    if not cash:
        return "0"
    remaining = len(s["lots"]) - s["rounds"]
    if remaining == 1:
        return "all"
    value = s["values"][s["rounds"]]
    target = cash * (value / 8) / remaining
    bids = [a for a in options if a.isdigit() and int(a) <= cash]
    return min(bids, key=lambda a: abs(int(a) - target))


def _bullets(s: State, options: list[str]) -> str | None:
    foe, mine = s["ammo"]
    if not foe and not mine:
        return "load"
    if not foe and mine and s["shields"][0]:
        return "shoot"
    if foe and not mine and not s["shields"][1]:
        return "guard"
    return None


def _tug(s: State, options: list[str]) -> str | None:
    foe, mine = s["energy"]
    if s["rounds"] == 6:
        return str(min(mine, 5))
    if s["position"] == -2:
        return str(min(foe, mine, 5))
    if foe == 0 and mine:
        return "1"
    return None


def _twenty(s: State, options: list[str]) -> str:
    return "hit" if _value(s["hands"][1]) < 17 else "stand"


def _unique(s: State, options: list[str]) -> str:
    if "ok" in options:
        return "ok"
    picks = s["picks"][1]
    available = [int(a) for a in options if a.isdigit() and int(a) not in picks]
    # Save small numbers for valuable rounds. Ties between spare picks stay random.
    n = s["rounds"]
    save = n + 1 < len(_PRIZES) and _PRIZES[n] < _PRIZES[n + 1]
    if save and len(picks) >= 1:
        return str(max(available))
    return str(available[0] if len(picks) == 2 else min(available))


def _balloon(s: State, options: list[str]) -> str:
    size = s["size"]
    if size == 8:
        return "bank"
    last = len(s["history"][1]) == 2
    if last and s["scores"][1] + balloon_value(size) > s["scores"][0] and size:
        return "bank"
    if "patch" in options and size >= 5:
        return "patch"
    return "pump" if size < 6 or last else "bank"


_STRATEGY = {
    "unique": _unique,
    "balloon": _balloon,
    "nim": _nim,
    "pairs": _pairs,
    "cipher": _cipher,
    "bluff": _bluff,
    "auction": _auction,
    "bullets": _bullets,
    "tug": _tug,
    "twenty": _twenty,
}


def order_training(key: str, state: State, options: list[str]) -> None:
    if options and (strategy := _STRATEGY.get(key)):
        choice = strategy(state, options)
        if choice in options:
            options.remove(choice)
            options.insert(0, choice)
