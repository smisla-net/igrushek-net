"""Edge cases for maps and late turns. No Telegram/network/database required."""

import json
from collections import deque
from copy import deepcopy
from itertools import permutations

import pytest

from app.games.tactics import courier, dig, field, fleet, mines, radio, stars, trail
from app.model import Invalid


def _reload(state):
    return json.loads(json.dumps(state))


def _check_rejection(module, s, player, action):
    before = _reload(s)
    with pytest.raises(Invalid):
        module.play(s, player, action)
    assert s == before


def _from_radar(s):
    """Read just the two player-facing charts. Never inspect a hidden state key."""
    mine_chart = radio.secret(s, 0, "?radar")
    current_chart = radio.secret(s, 1, "?radar")
    mines_at = {i for i in range(36) if field.address(i, 6) in mine_chart}
    rows = current_chart.splitlines()[1:7]
    arrows = []
    for n, row in enumerate(rows, 1):
        number, cells = row.split()
        assert number == str(n) and cells[::2] == "АБВГДЕ"
        arrows.extend(cells[1::2])
    assert len(mines_at) == 7 and len(arrows) == 36
    assert arrows[5] == "⚓"
    deltas = {"↑": -6, "↓": 6, "→": 1, "←": -1, "⚓": 0}
    currents = [pos + deltas[arrow] for pos, arrow in enumerate(arrows)]
    return mines_at, currents


def _plan(mines_at, currents):
    """Plan from shared information as two cooperating players would."""
    nearby = {"n": -6, "s": 6, "w": -1, "e": 1}
    queue = deque([(30, 3, [])])
    seen = set()
    while queue:
        origin, anchors, route = queue.popleft()
        if (origin, anchors) in seen or len(route) >= 8:
            continue
        seen.add((origin, anchors))
        for course, delta in nearby.items():
            dest = origin + delta
            if not (0 <= dest < 36) or dest in mines_at:
                continue
            if abs(dest % 6 - origin % 6) > 1:
                continue
            if currents[dest] == 5:
                return route + [(course, "drift")]
            if currents[dest] not in mines_at:
                queue.append((currents[dest], anchors, route + [(course, "drift")]))
            if anchors:
                queue.append((dest, anchors - 1, route + [(course, "anchor")]))
    pytest.fail("No route using the maps that were actually shown to players.")


def _solve_from_alerts():
    s = radio.new()
    route = _plan(*_from_radar(s))
    for direction, motion in route:
        radio.play(s, 0, direction)
        s = _reload(s)
        radio.play(s, 1, motion)
    assert s["result"] == 3 and s["pos"] == 5 and s["fuel"] == 8 - len(route)
    return len(route)


def test_route_solvable_from_two_alerts_alone(monkeypatch):
    for _ in range(40):
        _solve_from_alerts()
    monkeypatch.setattr(radio, "_winnable", lambda *_: False)
    _solve_from_alerts()


def test_radar_is_private_and_complete_at_every_coordinate():
    s = radio.new()
    original = deepcopy(s)
    # Locate the vessel on every map cell to exercise every possible report length.
    for pos in range(36):
        for dest in radio.NEIGHBORS[pos].values():
            s.update(pos=pos, course=dest, turn=1)
            for seat in (0, 1):
                body = radio.secret(s, seat, "?radar")
                assert 0 < len(body.encode("utf-16-le")) <= 380
            assert "★" in radio.secret(s, 1, "?radar")
    other = radio.new()
    other["drift"] = original["drift"]
    assert radio.secret(other, 1, "?radar") == radio.secret(original, 1, "?radar")
    other = radio.new()
    other["mines"] = original["mines"]
    assert radio.secret(other, 0, "?radar") == radio.secret(original, 0, "?radar")


def test_radio_final_fuel_port_cannot_consume_anchor_and_undo_costs_nothing():
    s = radio.new()
    s.update(pos=4, fuel=1, power=1, visited=[30, 4])
    radio.play(s, 0, "e")
    _check_rejection(radio, s, 1, "anchor")
    radio.play(s, 1, "back")
    assert s["pos"] == 4 and s["fuel"] == s["power"] == 1
    radio.play(s, 0, "e")
    radio.play(s, 1, "drift")
    assert s["result"] == 3 and s["power"] == 1 and s["fuel"] == 0


def test_radio_fuel_depleted_and_mine_before_drift():
    s = radio.new()
    s.update(pos=3, fuel=1, power=0, visited=[30, 3])
    s["drift"][4] = 5
    s["mines"] = [4, 7, 8, 10, 13, 15, 16]
    radio.play(s, 0, "e")
    _check_rejection(radio, s, 1, "anchor")
    mined = deepcopy(s)
    radio.play(mined, 1, "drift")
    assert mined["result"] == 4 and mined["pos"] == 4
    s["mines"][0] = 17
    s["drift"][4] = 3
    radio.play(s, 1, "drift")
    assert s["result"] == 4 and s["pos"] == 3 and s["fuel"] == 0


def _fleet_positions():
    return {
        "ships": [[[0, 1, 2], [16, 17], [30]], [[11, 17, 23], [31, 32], [0]]],
        "shots": [[3, 0, 11], [6, 0, 1, 2, 17]],
        "turn": 1,
        "log": "Попадание!",
    }


def test_fleet_private_projections_ignore_other_ships_and_own_fire():
    s = _fleet_positions()
    for owner in (0, 1):
        other = _reload(s)
        other["ships"][1 - owner] = [[6, 7, 8], [21, 22], [30]]
        other["shots"][owner] = [6, 13, 19]
        defense = fleet.defense(s, owner)
        assert defense == fleet.defense(other, owner)
        for action in ("?map", "?fleet"):
            text = fleet.secret(s, owner, action)
            assert text == fleet.secret(other, owner, action)
            assert "🔹" in text and "💥" in text
        for pos in range(36):
            hit = pos in s["shots"][1 - owner]
            if any(pos in ship for ship in s["ships"][owner]):
                expected = "💥" if hit else "🟩⚓"
            else:
                expected = "🔹" if hit else ""
            assert defense.grid[pos // 6][pos % 6] == expected
    assert fleet.view(s).grid[0][:3] == ["☠️"] * 3


@pytest.mark.parametrize("outsider", [-1, 2, False, True, None])
def test_fleet_private_maps_need_a_valid_seat(outsider):
    s = _fleet_positions()
    with pytest.raises(Invalid):
        fleet.defense(s, outsider)
    for action in ("?fleet", "?map"):
        with pytest.raises(Invalid):
            fleet.secret(s, outsider, action)


def test_hidden_hulls_never_removed_from_targets_and_fallback_fits():
    s = _fleet_positions()
    for owner in (0, 1):
        hull = [x for ship in s["ships"][owner] for x in ship]
        for mask in range(64):
            hits = {pos for i, pos in enumerate(hull) if mask & (1 << i)}
            s["shots"][1 - owner] = sorted(hits)
            cells = fleet._radar(s, 1 - owner)
            assert set(hull) - hits <= set(fleet._targets(cells))
        s["shots"][1 - owner] = list(range(36))
        for action in ("?map", "?fleet"):
            text = fleet.secret(s, owner, action)
            assert len(text.encode("utf-16-le")) <= 380
            assert text.count("×") == 6


def test_courier_simultaneous_delivery_draw_is_seat_symmetric(monkeypatch):
    monkeypatch.setattr(field.RNG, "choice", lambda options: options)
    for previous in permutations(courier.GOALS, 2):
        for delivered in ([0], [1], [0, 1]):
            pairs = courier._new_goals(list(previous), delivered)
            mirrored = courier._new_goals(list(reversed(previous)), [1 - p for p in delivered])
            assert sorted(pairs) == sorted(pair[::-1] for pair in mirrored)
            assert len(pairs) == (7 if len(delivered) == 2 else 2)
            for pair in pairs:
                assert pair[0] != pair[1]
                for p, goal in enumerate(pair):
                    assert (goal != previous[p]) == (p in delivered)


def test_courier_collision_delivers_to_new_owner_even_at_deadline():
    s = courier.new()
    s.update(pos=[1, 4], goals=[0, 20], rounds=11)
    courier.play(s, 1, "e")
    courier.play(s, 0, "w")
    assert s["goals"] == [20, 0] and s["scores"] == [0, 1] and s["result"] == 1


def test_dig_last_day_two_people_can_open_an_unexplored_tomb():
    s = dig.new()
    s.update(tombs=[0, 3, 12], opened=[0], survey=[0, 2, 13, 15, 7], rounds=5)
    for p in (1, 0):
        dig.play(s, p, "c12")
    assert s["result"] == 3 and dig.view(s).grid[3][0] == "🏆"


def test_stars_final_pulse_uses_the_same_dot_as_the_board():
    s = stars.new()
    s.update(board=stars.FULL ^ ((1 << 7) | (1 << 11) | (1 << 15)), moves=7, turn=1)
    assert stars.view(s).rows[2][3] == ("·", "c11")
    stars.play(s, 1, "c11")
    assert s["result"] == 3 and s["moves"] == 8


def test_trail_unspent_lie_and_spent_lie_cannot_be_told_apart():
    s = trail.new()
    trail.play(s, 0, "c0")
    trail.play(s, 1, "n")
    other = _reload(s)
    other["treasure"] = 24
    trail.play(s, 0, "truth")
    trail.play(other, 0, "lie")
    trail.play(s, 1, "e")
    trail.play(other, 1, "e")
    assert trail.view(s) == trail.view(other)
    assert trail.secret(s, 1, "?clue") == trail.secret(other, 1, "?clue")
    assert trail.secret(s, 0, "?clue") != trail.secret(other, 0, "?clue")
    _check_rejection(trail, other, 0, "lie")


def test_mines_flood_stops_at_numbers_without_detonating_any_mine():
    for pos in range(36):
        s = mines.new()
        mines.play(s, 0, f"c{pos}")
        assert set(s["open"]).isdisjoint(s["mines"])
        assert s["scores"] == [1, 0]
