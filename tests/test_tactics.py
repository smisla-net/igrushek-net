"""Exercise each game using the same JSON and action boundary as a callback."""

import json
from collections import deque
from copy import deepcopy
from itertools import combinations
from random import Random

import pytest

from app.games.tactics import (
    GAMES,
    capture,
    courier,
    dig,
    ferry,
    field,
    fleet,
    mines,
    radio,
    stars,
    trail,
)
from app.model import Invalid


def _reject(game, state, player, action):
    before = deepcopy(state)
    with pytest.raises(Invalid):
        game.play(state, player, action)
    assert state == before


def _actions(v):
    return [a for row in v.rows for _, a in row if not a.startswith("?") and a != "-"]


@pytest.mark.parametrize("game", GAMES, ids=lambda g: g.key)
def test_playable_from_buttons_alone(game):
    assert 0 < len(game.rules) <= 450 and 0 < len(game.summary) <= 70
    rng = Random(317)
    for _ in range(4):
        s = game.new()
        _reject(game, s, False, "c0")
        _reject(game, s, 2, "c0")
        _reject(game, s, 0, "-")
        for _ in range(76):
            snapshot = json.loads(json.dumps(s))
            assert snapshot == s
            v = game.view(s)
            assert v.status and 1 <= len(v.lines) <= 4 and v.grid
            assert sum(map(len, v.rows)) <= 80
            assert all(1 <= len(row) <= 8 for row in v.rows)
            for row in v.rows:
                for label, key in row:
                    assert label and 0 < len(key.encode("ascii")) <= 20
                    if key.startswith("?"):
                        for actor in (0, 1):
                            alert = game.secret(s, actor, key)
                            assert 0 < len(alert.encode("utf-16-le")) <= 380
                        with pytest.raises(Invalid):
                            game.secret(s, -1, key)
            assert s == snapshot and game.view(s) == v
            s = snapshot
            if "result" in s:
                assert s["result"] in ((3, 4) if game.category == "coop" else (0, 1, 2))
                assert not v.rows
                _reject(game, s, 0, "c0")
                break
            options = _actions(v)
            if "turn" in s:
                actor = s["turn"]
                _reject(game, s, 1 - actor, options[0])
            else:
                actor = rng.choice([p for p in (0, 1) if s["pending"][p] is None])
            if s.get("lied") and "lie" in options:
                options.remove("lie")
            if "back" in options:
                options.remove("back")
            game.play(s, actor, rng.choice(options))
        else:
            pytest.fail(f"Non-terminating {game.key}")


@pytest.mark.parametrize("module", [courier, dig, ferry])
def test_orders_are_private_until_both_commit(module):
    s = module.new()
    options = _actions(module.view(s))
    views = []
    for option in options:
        test = deepcopy(s)
        module.play(test, 1, option)
        _reject(module.GAME, test, 1, options[0])
        views.append(module.view(test))
        module.play(test, 0, options[0])
        assert test["pending"] == [None, None]
        assert test["rounds"] == 1
    assert all(view == views[0] for view in views)


def test_ship_placement_and_disclosure():
    initial = fleet.view(fleet.new())
    for _ in range(100):
        s = fleet.new()
        assert initial == fleet.view(s)
        for p, ships in enumerate(s["ships"]):
            assert [len(ship) for ship in ships] == [3, 2, 1]
            occupied = set()
            for ship in ships:
                assert all(0 <= pos < 36 for pos in ship)
                assert all(field.nearby(pos, 6).isdisjoint(occupied) for pos in ship)
                occupied.update(ship)
            own = fleet.secret(s, p, "?fleet")
            assert all(field.address(pos, 6) in own for pos in occupied)
            assert len(occupied) == 6


def test_fleet_miss_extra_turn_sink_and_win():
    s = fleet.new()
    s["ships"] = [[[0, 1, 2], [16, 17], [30]], [[11, 17, 23], [31, 32], [0]]]
    fleet.play(s, 0, "c3")
    assert s["turn"] == 1
    fleet.play(s, 1, "c0")
    assert s["turn"] == 1
    assert fleet.view(s).grid[0][0] == "💥"
    _reject(fleet.GAME, s, 1, "c7")
    assert "А1×" in fleet.secret(s, 0, "?fleet")
    _reject(fleet.GAME, s, 1, "c0")
    for ship in s["ships"][0]:
        for pos in ship:
            if pos:
                fleet.play(s, 1, f"c{pos}")
        if ship[0] == 0:
            assert fleet.view(s).grid[0][2] == "☠️"
            _reject(fleet.GAME, s, 1, "c6")
    assert s["result"] == 1


def _solve_radio(s):
    # Try actual engine moves. One shortest prefix suffices per position and battery.
    to_visit = deque([s])
    seen = set()
    while to_visit:
        s = to_visit.popleft()
        key = s["pos"], s["power"]
        if key in seen:
            continue
        seen.add(key)
        for course in _actions(radio.view(s)):
            step = deepcopy(s)
            radio.play(step, 0, course)
            for engine in _actions(radio.view(step)):
                if engine == "back":
                    continue
                moved = deepcopy(step)
                radio.play(moved, 1, engine)
                if moved.get("result") == 3:
                    return moved
                if "result" not in moved:
                    to_visit.append(moved)
    pytest.fail("No legal route")


def test_radio_map_always_has_a_legal_route(monkeypatch):
    for _ in range(8):
        assert _solve_radio(radio.new())["pos"] == radio.PORT
    monkeypatch.setattr(radio, "_winnable", lambda *_: False)
    assert _solve_radio(radio.new())["pos"] == radio.PORT


def test_radio_drift_anchor_and_privacy():
    s = radio.new()
    s["mines"] = [18, 2, 7, 8, 15, 27, 34]
    s["drift"][24] = 18
    other = radio.new()
    assert radio.view(other) == radio.view(s)
    assert "А4" in radio.secret(s, 0, "?radar")
    _reject(radio.GAME, s, 0, "w")
    radio.play(s, 0, "n")
    assert "А5 → А4" in radio.secret(s, 1, "?radar")
    radio.play(s, 1, "back")
    assert s["fuel"] == 8 and s["power"] == 3
    radio.play(s, 0, "n")
    fail = deepcopy(s)
    radio.play(fail, 1, "drift")
    assert fail["result"] == 4 and fail["pos"] == 18
    radio.play(s, 1, "anchor")
    assert s["pos"] == 24 and s["fuel"] == 7 and s["power"] == 2
    radio.play(s, 0, "n")
    radio.play(s, 1, "anchor")
    assert s["result"] == 4


def test_trail_clues_lie_then_reverse_roles():
    s = trail.new()
    _reject(trail.GAME, s, 0, "c12")
    trail.play(s, 0, "c0")
    alternate = trail.new()
    trail.play(alternate, 0, "c24")
    assert trail.view(s) == trail.view(alternate)
    assert trail.secret(s, 1, "?clue") == trail.secret(alternate, 1, "?clue")
    trail.play(s, 1, "n")
    assert "теплее" in trail.secret(s, 0, "?clue")
    trail.play(s, 0, "lie")
    assert "холоднее" in trail.secret(s, 1, "?clue")
    trail.play(s, 1, "n")
    _reject(trail.GAME, s, 0, "lie")
    trail.play(s, 0, "truth")
    trail.play(s, 1, "w")
    trail.play(s, 0, "truth")
    trail.play(s, 1, "w")
    assert s["owner"] == s["turn"] == 1 and not s["lied"]
    assert s["treasure"] is None and not s["clues"]
    trail.play(s, 1, "c13")
    trail.play(s, 0, "e")
    assert s["result"] == 0


@pytest.mark.parametrize("target,expected", [(0, 2), (4, 0)])
def test_trail_compares_distance_after_two_failed_searches(target, expected):
    s = trail.new()
    for owner in (0, 1):
        trail.play(s, owner, "c0" if owner == 0 else f"c{target}")
        for index, step in enumerate("ewewe"):
            trail.play(s, 1 - owner, step)
            if index < 4:
                trail.play(s, owner, "truth")
    assert s["result"] == expected and max(s["scores"]) < 0


def test_courier_swap_wraparound_and_delivery():
    s = courier.new()
    first = s["goals"].copy()
    courier.play(s, 0, "e")
    courier.play(s, 1, "w")
    assert s["goals"] == first[::-1] and s["pos"] == [12, 12]
    s.update(pos=[4, 22], goals=[0, 20], scores=[1, 1])
    courier.play(s, 0, "e")
    courier.play(s, 1, "ww")
    assert s["result"] == 2 and s["scores"] == [2, 2]


def test_ferry_overload_different_docks_and_equal_capacity():
    s = ferry.new()
    s["space"] = [2, 4, 5]
    _reject(ferry.GAME, s, 0, "b03")
    ferry.play(s, 0, "b02")
    ferry.play(s, 1, "b01")
    assert s["scores"] == [0, 0]
    ferry.play(s, 0, "b23")
    ferry.play(s, 1, "b22")
    assert s["scores"] == [3, 2]
    for _ in range(3):
        ferry.play(s, 0, "b02")
        ferry.play(s, 1, "b11")
    assert s["result"] == 0 and s["scores"] == [21, 8]


def test_dig_survey_meet_and_complete():
    s = dig.new()
    s["tombs"] = [0, 5, 9]
    dig.play(s, 0, "c0")
    assert "А1" in dig.secret(s, 0, "?pick")
    dig.play(s, 1, "c1")
    assert dig.view(s).grid[0][:2] == ["🏺", "2"]
    _reject(dig.GAME, s, 0, "c1")
    for player in [0, 1]:
        dig.play(s, player, "c0")
    assert dig.view(s).grid[0][0] == "🏆"
    _reject(dig.GAME, s, 1, "c0")
    for player in [1, 0]:
        dig.play(s, player, "c5")
    assert s["result"] == 3


def test_mines_opening_safe_and_flood(monkeypatch):
    for pos in range(36):
        s = mines.new()
        mines.play(s, 0, f"c{pos}")
        assert pos not in s["mines"] and len(set(s["mines"])) == 6
        assert s["scores"] == [1, 0]
    monkeypatch.setattr(field.RNG, "sample", lambda *_: list(range(30, 36)))
    s = mines.new()
    mines.play(s, 0, "c0")
    assert len(s["open"]) == 30 and s["result"] == 0
    assert mines.view(s).grid[4] == ["2", "3", "3", "3", "3", "2"]
    s = mines.new()
    mines.play(s, 0, "c24")
    for i in range(30, 36):
        mines.play(s, s["turn"], f"c{i}")
    assert s["scores"] == [-5, -6] and s["result"] == 0


def test_capture_flips_neighbors_protects_forts_and_skips():
    s = capture.new()
    _reject(capture.GAME, s, 0, "c6")
    s["board"] = [0] * 25
    s["board"][24] = 1
    s["board"][14] = 1
    s["board"][19] = s["board"][6] = None
    capture.play(s, 0, "c19")
    assert s["board"][24] == 1 and s["board"][14] == 0
    assert s["turn"] == 0
    capture.play(s, 0, "c6")
    assert s["result"] == 0


def test_stars_solution_for_generated_puzzles():
    # Meet in the middle. Each side can always finish in at most three pulses.
    patterns = []
    for player in (0, 1):
        pulses = [stars._pulse(i, player) for i in range(16)]
        options = {mask: (i,) for i, mask in enumerate(pulses)}
        for a, b, c in combinations(range(16), 3):
            options[pulses[a] ^ pulses[b] ^ pulses[c]] = (a, b, c)
        patterns.append(options)
    for _ in range(20):
        s = stars.new()
        assert 0 < s["board"] < stars.FULL
        wanted = s["board"] ^ stars.FULL
        horizontal, vertical = next(
            (moves, patterns[1][wanted ^ mask])
            for mask, moves in patterns[0].items()
            if wanted ^ mask in patterns[1]
        )
        for pair in zip(horizontal + (0, 0), vertical + (0, 0), strict=False):
            for player, cell in enumerate(pair):
                if "result" not in s:
                    stars.play(s, player, f"c{cell}")
        assert s["result"] == 3 and s["moves"] <= 6
