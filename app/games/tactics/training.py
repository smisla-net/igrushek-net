"""Seat ② tactics. Opponent secrets and uncommitted orders are never inputs to scoring."""

from itertools import chain

from app.model import State

from . import capture, courier, ferry, fleet, mines, trail
from .field import RNG, nearby, steps


def _best(scores: dict[str, float]) -> str:
    value = max(scores.values())
    return RNG.choice([action for action, score in scores.items() if score == value])


def _fire(s: State, actions: list[str]) -> str:
    radar = list(chain.from_iterable(fleet.view(s).grid))
    wounds = {i for i, v in enumerate(radar) if v == "💥"}
    neighbors = {i: nearby(i, fleet.SIZE) for i in wounds}
    heat = {action: 0 for action in actions}
    for ship in chain.from_iterable(fleet.PLACEMENTS):
        if any(radar[i] not in ("·", "💥") for i in ship):
            continue
        # A wounded square next to a candidate hull must be part of that hull.
        if any(not neighbors[p].isdisjoint(ship) for p in wounds.difference(ship)):
            continue
        weight = 50 ** len(wounds.intersection(ship))
        for pos in ship:
            key = f"c{pos}"
            if key in heat:
                heat[key] += weight
    return _best(heat)


def _sweep(s: State, actions: list[str]) -> str | None:
    if s.get("flag_mode"):
        return "cancel" if "cancel" in actions else None
    visible = list(chain.from_iterable(mines.view(s).grid))
    numbers = {i: int(v or 0) for i, v in enumerate(visible) if not v or v.isdigit()}
    bombs = {i for i, v in enumerate(visible) if v == "💥"}
    safe = set()
    # A flag is only a guess. Include it in the equations, never in the moves.
    covered = {i for i, v in enumerate(visible) if v in ("·", "🚩")}
    playable = {i for i in covered if visible[i] == "·" and f"c{i}" in actions}
    if not playable:
        return None
    # Propagate local constraints. Never infer unseen information from the actual mine list.
    while True:
        count = len(safe) + len(bombs)
        for pos, clue in numbers.items():
            area = mines.NEIGHBORS[pos]
            unknown = (covered & area) - bombs - safe
            left = clue - len(area & bombs)
            if left == 0:
                safe.update(unknown)
            elif left == len(unknown):
                bombs.update(unknown)
        if candidates := safe & playable:
            return f"c{RNG.choice(sorted(candidates))}"
        if count == len(bombs) + len(safe):
            break
    # If there is no forced safe move, avoid dense neighborhoods.
    risk = {}
    for pos, clue in numbers.items():
        area = mines.NEIGHBORS[pos]
        unknown = (area & covered) - bombs
        for loc in unknown:
            risk[loc] = max(risk.get(loc, 0), (clue - len(area & bombs)) / len(unknown))
    choices = playable - bombs
    default = (mines.COUNT - len(bombs)) / max(1, len(covered - bombs))
    if not choices:
        return f"c{RNG.choice(sorted(playable))}"
    return _best({f"c{i}": -risk.get(i, default) for i in choices})


def _claim(s: State, actions: list[str]) -> str:
    def value(after):
        board = after["board"]
        if "result" in after:
            return 100 if after["result"] == 1 else -100
        return 4 * (board.count(1) - board.count(0)) + len(capture._moves(board, 1))

    scores = {}
    for action in actions:
        moved = {**s, "board": s["board"].copy()}
        capture.play(moved, 1, action)
        replies = []
        if moved["turn"] == 0 and "result" not in moved:
            for pos in capture._moves(moved["board"], 0):
                reply = {**moved, "board": moved["board"].copy()}
                capture.play(reply, 0, f"c{pos}")
                replies.append(value(reply))
        scores[action] = min(replies, default=value(moved))
    return _best(scores)


def _deliver(s: State, actions: list[str]) -> str:
    target = divmod(s["goals"][1], courier.SIZE)
    scores = {}
    for action in actions:
        after = courier._move(s["pos"][1], action)
        cell = divmod(after, courier.SIZE)
        # One stride can reach any other point along its row or column.
        scores[action] = sum(a == b for a, b in zip(cell, target, strict=True))
    return _best(scores)


def _sail(s: State, actions: list[str]) -> str:
    tickets = ferry._tickets(s)
    # Mix high-yield trips and safer departures, regardless of the human's ticket.
    order = []
    for action in actions:
        ship, count = tickets[action]
        capacity = s["space"][ship]
        profit = count * ferry.FARES[ship]
        risk = (count + 3 - capacity) / 3
        order.append((profit * (1 - 0.45 * max(0, risk)), action))
    choices = [a for _, a in sorted(order, reverse=True)[:3]]
    return RNG.choices(choices, weights=[5, 3, 2][: len(choices)])[0]


def _hunt(s: State, actions: list[str]) -> str:
    if s["phase"] == "hide":
        # Keep an accidental win on the very first step unlikely.
        candidates = [a for a in actions if trail._distance(int(a[1:]), trail.CENTER) >= 2]
        return RNG.choice(candidates or actions)
    if s["phase"] == "hint":
        return "lie" if "lie" in actions and not s["lied"] and RNG.random() < 0.35 else "truth"

    # As seeker the bot only knows the path and the hints it actually received.
    # Keep hypotheses with at most one contradiction, weighting consistent ones more.
    path, hints = s["path"], s["clues"]
    possible = {}
    for loc in trail.SPOTS:
        if loc in path:
            continue
        distances = [trail._distance(pos, loc) for pos in path]
        lies = sum((distances[i + 1] < distances[i]) != warm for i, warm in enumerate(hints))
        if lies <= 1:
            possible[loc] = 3 if not lies else 1
    next_steps = steps(path[-1], trail.SIZE)
    remaining = trail.BUDGET - len(path)
    scores = {}
    for action in actions:
        dest = next_steps[action]
        score = 0
        for loc, weight in possible.items():
            distance = trail._distance(dest, loc)
            if distance <= remaining:
                score += weight * (12 if distance == 0 else 6 - distance)
        scores[action] = score
    return _best(scores)


_POLICY = {
    "fleet": _fire,
    "mines": _sweep,
    "capture": _claim,
    "courier": _deliver,
    "ferry": _sail,
    "trail": _hunt,
}


def training_move(key: str, state: State, options: list[str]) -> str | None:
    """Choose one legal move for seat ②, without mutating the game."""
    policy = _POLICY.get(key)
    if policy is None or not options or "result" in state:
        return None
    return policy(state, options)
