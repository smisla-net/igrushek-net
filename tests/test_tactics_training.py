"""The computer has exactly the same information and moves as the human."""

from copy import deepcopy
from random import Random

import pytest

from app.games.tactics import capture, courier, ferry, fleet, mines, radio, trail, training_move
from app.games.tactics.field import RNG


def moves(game, state):
    return [k for row in game.view(state).rows for _, k in row if k != "-" and not k.startswith("?")]


@pytest.mark.parametrize("module", [capture, courier, ferry, fleet, mines, trail])
def test_opponent_plays_to_completion(module):
    game = module.GAME
    rng = Random(44)
    for _ in range(10):
        state = game.new()
        for _ in range(74):
            if "result" in state:
                break
            actions = moves(game, state)
            player = state.get("turn")
            if player is None:
                player = int(state["pending"][0] is not None)
            if player == 0:
                if state.get("lied") and "lie" in actions:
                    actions.remove("lie")
                chosen = rng.choice(actions)
            else:
                before = deepcopy(state)
                chosen = training_move(game.key, state, actions)
                assert state == before and chosen in actions
            game.play(state, player, chosen)
        assert state["result"] in (0, 1, 2)
        assert training_move(game.key, state, []) is None


def test_missing_policy():
    assert training_move("radio", radio.new(), ["n"]) is None


def test_fleet_finishes_known_cruiser():
    s = fleet.new()
    s["turn"] = 1
    s["ships"][0] = [[0, 1, 2], [23, 29], [15]]
    s["shots"][1] = [0, 1]
    assert training_move("fleet", s, moves(fleet.GAME, s)) == "c2"


def test_mine_sweep_uses_visible_safe_border():
    s = mines.new()
    s.update(turn=1, open=[0, 1], mines=[1, 10, 20, 27, 31, 33])
    # A1 shows 1, Б1 has already exploded. Only A2 and Б2 are guaranteed safe.
    assert training_move("mines", s, moves(mines.GAME, s)) in ("c6", "c7")


def test_seeker_uses_clues_and_ignores_hiding_place(monkeypatch):
    monkeypatch.setattr(RNG, "choice", lambda values: values[0])
    hunting = trail.new()
    trail.play(hunting, 0, "c0")
    trail.play(hunting, 1, "n")
    trail.play(hunting, 0, "truth")
    first = training_move("trail", hunting, moves(trail.GAME, hunting))
    assert first in ("n", "e", "w")
    hunting["treasure"] = 24
    hunting["lied"] = True
    assert first == training_move("trail", hunting, moves(trail.GAME, hunting))


def test_no_peeking_at_simultaneous_orders(monkeypatch):
    monkeypatch.setattr(RNG, "choice", lambda values: values[0])
    monkeypatch.setattr(RNG, "choices", lambda values, weights: values[:1])
    for game in [courier.GAME, ferry.GAME]:
        s = game.new()
        options = moves(game, s)
        choices = set()
        for action in options:
            candidate = deepcopy(s)
            game.play(candidate, 0, action)
            choices.add(training_move(game.key, candidate, options))
        assert len(choices) == 1
