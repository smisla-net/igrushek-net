from copy import deepcopy

import pytest

from app.catalog import train
from app.games.duels import BALLOON, UNIQUE, order_training
from app.model import Invalid


def illegal(game, s, player, action):
    before = deepcopy(s)
    with pytest.raises(Invalid):
        game.play(s, player, action)
    assert s == before


def triple(s, numbers):
    p = s["turn"]
    for n in numbers:
        UNIQUE.play(s, p, n)
    UNIQUE.play(s, p, "ok")


def test_unique_public_view_blind_even_after_confirmation():
    one, two = UNIQUE.new(), UNIQUE.new()
    for a, b in zip("123", "789", strict=True):
        UNIQUE.play(one, 0, a)
        UNIQUE.play(two, 0, b)
        assert UNIQUE.view(one) == UNIQUE.view(two)
    for s in (one, two):
        UNIQUE.play(s, 0, "ok")
        illegal(UNIQUE, s, 0, "undo")
        illegal(UNIQUE, s, 1, "ok")
    assert UNIQUE.view(one) == UNIQUE.view(two)
    assert UNIQUE.secret(one, 1, "?mine") == UNIQUE.secret(two, 1, "?mine")
    assert UNIQUE.secret(one, 0, "?mine") != UNIQUE.secret(two, 0, "?mine")


def test_unique_blocked_numbers_round_values_and_undo():
    s = UNIQUE.new()
    illegal(UNIQUE, s, 1, "2")
    illegal(UNIQUE, s, 0, "undo")
    UNIQUE.play(s, 0, "3")
    illegal(UNIQUE, s, 0, "3")
    UNIQUE.play(s, 0, "undo")
    triple(s, "134")
    triple(s, "125")
    assert s["scores"] == [0, 1] and s["low"] == 2
    illegal(UNIQUE, s, 1, "5")
    triple(s, "346")
    triple(s, "256")
    assert s["scores"] == [2, 1] and s["low"] == 2
    for pair in (("789", "987"), ("456", "123"), ("456", "789")):
        for picks in pair:
            triple(s, picks)
    assert s["scores"] == [7, 1] and s["result"] == 0
    assert not UNIQUE.view(s).rows


def test_unique_draw_and_no_early_reveal():
    s = UNIQUE.new()
    for numbers in ("123", "456", "321", "654", "987"):
        triple(s, numbers)
        triple(s, numbers[::-1])
        assert s["low"] == 0
    assert s["result"] == 2 and s["scores"] == [0, 0]


def test_balloon_risk_and_one_use_valve():
    s = BALLOON.new()
    s["pop"] = 3
    illegal(BALLOON, s, 0, "bank")
    illegal(BALLOON, s, 0, "patch")
    for _ in range(2):
        BALLOON.play(s, 0, "pump")
    assert "14%" in BALLOON.view(s).status
    BALLOON.play(s, 0, "patch")
    assert s["scores"] == [3, 0] and s["saved"] == [False, True]
    s["pop"] = 9
    for action in ("pump", "pump", "patch", "bank"):
        BALLOON.play(s, 1, action)
    assert s["scores"] == [3, 6] and not any(s["saved"])
    s["pop"] = 3
    for _ in range(2):
        BALLOON.play(s, 0, "pump")
    illegal(BALLOON, s, 0, "patch")
    BALLOON.play(s, 0, "pump")
    assert s["history"] == [[3, 0], [6]]


def test_balloon_peak_and_total():
    s = BALLOON.new()
    for p in (0, 1) * 3:
        s["pop"] = 9
        for _ in range(8):
            BALLOON.play(s, p, "pump")
        illegal(BALLOON, s, p, "pump")
        assert BALLOON.view(s).rows == [[("Забрать 36", "bank")]]
        BALLOON.play(s, p, "bank")
    assert s["scores"] == [108, 108] and s["result"] == 2
    assert not BALLOON.view(s).rows


def test_balloon_training_and_view_ignore_secrets():
    s = BALLOON.new()
    s.update(turn=1, size=5, pop=6)
    t = dict(s, pop=9)
    assert BALLOON.view(s) == BALLOON.view(t)
    for state in (s, t):
        actions = ["pump", "bank", "patch"]
        order_training("balloon", state, actions)
        assert actions[0] == "patch"


@pytest.mark.parametrize("game", [BALLOON, UNIQUE])
def test_catalog_full_training(game):
    s = game.new()
    for _ in range(5):
        if "result" in s:
            break
        assert s["turn"] == 0
        if game is UNIQUE:
            triple(s, "456" if s["rounds"] % 2 else "123")
        else:
            game.play(s, 0, "pump")
            game.play(s, 0, "bank")
        train(game, s)
    assert "result" in s
