"""Last matchstick. Exercise new boards, in-flight legacy cards and both training policies."""

import json
from copy import deepcopy
from itertools import permutations, product

import pytest

from app.catalog import train
from app.games.duels import NIM, order_training
from app.games.duels.personal import hint
from app.model import Invalid


def buttons(state):
    return {action: label for row in NIM.view(state).rows for label, action in row}


def test_new_deal_and_single_tap_example():
    state = NIM.new()
    assert len(set(state["piles"])) == 3
    assert all(7 <= count <= 10 for count in state["piles"])
    assert 24 <= sum(state["piles"]) <= 27
    assert "от 1 до 3" in NIM.rules and "Б −2" in NIM.rules
    assert "от 1 до 3" in NIM.view(state).status
    assert "от 1 до 3" in hint(NIM, state, 0)
    assert "до 3" in hint(NIM, state, 1)
    assert len(NIM.rules.encode("utf-16-le")) <= 390
    assert buttons(state) == {
        f"{key}{count}": f"{letter} −{count}"
        for key, letter in zip("abc", "АБВ", strict=True)
        for count in (1, 2, 3)
    }
    before = state["piles"].copy()
    NIM.play(state, 0, "b2")
    assert state["piles"] == [before[0], before[1] - 2, before[2]]
    assert state["turn"] == 1
    assert [row.count("🔥") for row in NIM.view(state).grid] == state["piles"]
    assert len({len(row) for row in NIM.view(state).grid}) == 1


def test_invalid_moves_do_not_spend_turn_or_change_board():
    state = NIM.new() | {"piles": [10, 2, 0]}
    assert set(buttons(state)) == {"a1", "a2", "a3", "b1", "b2"}
    before = deepcopy(state)
    for action in ("a0", "a4", "a6", "a9", "a10", "b3", "c1", "d1", "a١", "a-1", "a01", "a1b2", ""):
        with pytest.raises(Invalid):
            NIM.play(state, 0, action)
        assert state == before
    with pytest.raises(Invalid):
        NIM.play(state, 1, "a3")
    assert state == before


def test_legacy_saved_card_keeps_its_own_limit_after_reload():
    legacy = {"piles": [6, 4, 2], "turn": 0, "last": "", "_step": 4}
    assert buttons(legacy)["a6"] == "А −6"
    assert "прежним правилам" in NIM.view(legacy).status
    assert "целый ряд" in hint(NIM, legacy, 0)
    NIM.play(legacy, 0, "a6")
    legacy = json.loads(json.dumps(legacy))
    assert legacy["piles"] == [0, 4, 2]
    assert "b4" in buttons(legacy)
    NIM.play(legacy, 1, "b4")
    assert legacy["piles"] == [0, 0, 2]
    modern = json.loads(json.dumps(NIM.new() | {"piles": [0, 4, 2]}))
    assert "b4" not in buttons(modern)
    with pytest.raises(Invalid):
        NIM.play(modern, 0, "b4")


def test_emptying_one_row_is_safe_but_last_stick_loses():
    s = NIM.new() | {"piles": [3, 0, 1]}
    NIM.play(s, 0, "a3")
    assert "result" not in s and buttons(s) == {"c1": "В −1"}
    assert "В −1" in NIM.view(s).status
    assert "взять тебе" in hint(NIM, s, 1)
    assert "сопернику последнюю" in hint(NIM, s, 0)
    NIM.play(s, 1, "c1")
    assert s["result"] == 0 and not buttons(s)
    assert "② взял последнюю" in NIM.view(s).status
    with pytest.raises(Invalid):
        NIM.play(s, 0, "a1")


def test_every_new_deal_needs_at_least_nine_moves():
    for start in permutations(range(7, 11), 3):
        state = NIM.new() | {"piles": list(start)}
        moves = 0
        while "result" not in state:
            action = max(buttons(state), key=lambda a: int(a[1]))
            NIM.play(state, state["turn"], action)
            moves += 1
        assert moves == sum((n + 2) // 3 for n in start) and moves >= 9


@pytest.mark.parametrize(("legacy", "maximum", "limit"), [(False, 10, 3), (True, 6, 6)])
def test_training_against_every_position(legacy, maximum, limit):
    # Independent bottom-up oracle. Children appear earlier in product order.
    # Arriving at an empty board wins because the previous player took the last.
    solved = {(0, 0, 0): True}
    for piles in product(range(maximum + 1), repeat=3):
        if not any(piles):
            continue
        state = {"piles": list(piles), "turn": 1, "last": ""}
        if not legacy:
            state["nim_limit"] = 3
        wins = {}
        for row, n in enumerate(piles):
            for count in range(1, min(n, limit) + 1):
                remaining = list(piles)
                remaining[row] -= count
                wins["abc"[row] + str(count)] = not solved[tuple(remaining)]
        solved[piles] = any(wins.values())
        actions = list(buttons(state))
        assert set(actions) == set(wins)
        # A stale button from a pre-limit keyboard cannot become the preferred move.
        actions.insert(0, "a6" if not legacy else "a9")
        order_training("nim", state, actions)
        assert wins[actions[0]] == solved[piles]
        train(NIM, state)
        child = tuple(state["piles"])
        assert (not solved[child]) == solved[piles]
        if not any(child):
            assert state["result"] == 0
        else:
            assert state["turn"] == 0
