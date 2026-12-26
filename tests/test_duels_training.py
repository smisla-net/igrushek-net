"""The training player has the same information budget as a human in seat ②."""

from copy import deepcopy

import pytest

from app.catalog import TRAIN, train
from app.games.duels import (
    AUCTION,
    BLUFF,
    BULLETS,
    CIPHER,
    GAMES,
    NIM,
    PAIRS,
    TUG,
    TWENTY,
    order_training,
)
from app.model import Invalid


@pytest.mark.parametrize("game", [g for g in GAMES if g.key in TRAIN], ids=lambda g: g.key)
def test_catalog_training_returns_control_until_result(game):
    s = game.new()
    for _ in range(200):
        train(game, s)
        if "result" in s:
            assert s["result"] in (0, 1, 2)
            return
        assert s.get("turn", 0) == 0
        if "pending" in s:
            assert s["pending"] == [None, None]
        for _, action in (item for row in game.view(s).rows for item in row):
            if action.startswith("?") or action in ("-", "undo", "back"):
                continue
            try:
                game.play(s, 0, action)
            except Invalid:
                continue
            break
        else:
            pytest.fail("No legal human move")
    pytest.fail("Match did not finish")


def pick(game, state):
    saved = deepcopy(state)
    options = [
        a
        for row in game.view(state).rows
        for _, a in row
        if not a.startswith("?") and a not in ("-", "undo")
    ]
    original = options.copy()
    order_training(game.key, state, options)
    assert state == saved
    assert sorted(options) == sorted(original)
    return options[0]


@pytest.mark.parametrize("game", [AUCTION, BULLETS, TUG])
def test_training_blind_to_pending_opponent_move(game):
    s = game.new()
    first = pick(game, s)
    options = [a for row in game.view(s).rows for _, a in row]
    for action in options:
        s["pending"][0] = action
        assert pick(game, s) == first


def test_memory_requires_public_reveal():
    s = PAIRS.new()
    s["deck"] = list("0123456701234567")
    PAIRS.play(s, 0, "2")
    PAIRS.play(s, 0, "4")
    # No knowledge of either matching position yet. Prefer a fresh cell.
    assert pick(PAIRS, s) not in {"2", "4"}
    PAIRS.play(s, 1, "10")
    assert pick(PAIRS, s) == "2"
    PAIRS.play(s, 1, "2")
    assert s["scores"] == [0, 1]


def test_card_and_dice_decisions_ignore_enemy_hand():
    s = TWENTY.new()
    s.update(turn=1, hands=[["3♦", "7♠"], ["8♦", "8♠"]])
    assert pick(TWENTY, s) == "hit"
    s["hands"][0] = ["К♠", "Т♣"]
    assert pick(TWENTY, s) == "hit"
    s["hands"][1].append("5♦")
    assert pick(TWENTY, s) == "stand"
    s = BLUFF.new()
    s.update(turn=1, offer=[3, 4], dice=[[4] * 5, [2, 2, 2, 3, 1]])
    assert pick(BLUFF, s) == "call"
    s["dice"][0] = [1] * 5
    assert pick(BLUFF, s) == "call"


def test_nim_leaves_odd_ones_when_possible():
    s = NIM.new()
    s.update(turn=1, piles=[2, 1, 1])
    assert pick(NIM, s) == "a1"
    s["piles"] = [2, 1, 0]
    assert pick(NIM, s) == "a2"


def test_cipher_uses_only_public_hints():
    s = CIPHER.new()
    # All of 123 are in the code but none are correctly placed. The order 231
    # is the only solution satisfying both observations below.
    s.update(
        turn=1,
        guesses=[["456", "543", "432"], ["123", "234"]],
        observations=[[], [["123", 0, 3], ["234", 2, 0]]],
        codes=["231", "123"],
    )
    first = pick(CIPHER, s)
    assert first == "2"
    s["codes"][0] = "654"
    assert pick(CIPHER, s) == first
    CIPHER.play(s, 1, first)
    assert pick(CIPHER, s) == "3"


def test_other_games_preserve_original_order():
    options = ["b", "a", "c"]
    order_training("unknown", {}, options)
    assert options == ["b", "a", "c"]
