"""The chess keyboard must describe captures even when the landing square is empty."""

from copy import deepcopy

import pytest

from app.games.boards import CHESS
from app.model import Invalid


def _buttons(state):
    return {a: symbol for row in CHESS.view(state).rows for symbol, a in row if a != "-"}


def _opening(uci):
    state = CHESS.new()
    for move in uci.split():
        player = state["turn"]
        CHESS.play(state, player, "s" + move[:2])
        CHESS.play(state, player, "m" + move)
    return state


@pytest.mark.parametrize(
    "opening,capture,quiet,last",
    [
        ("e2e4 a7a6 e4e5 d7d5", "e5d6", "e5e6", "exd6"),
        ("a2a3 e7e5 a3a4 e5e4 d2d4", "e4d3", "e4e3", "exd3"),
    ],
)
def test_en_passant_for_either_color(opening, capture, quiet, last):
    state = _opening(opening)
    player = state["turn"]
    CHESS.play(state, player, "s" + capture[:2])
    before = deepcopy(state)
    assert _buttons(state)["m" + capture] == "🎯"
    assert _buttons(state)["m" + quiet] == "🟢"
    assert state == before
    CHESS.play(state, player, "m" + capture)
    assert state["last"] == last
    assert CHESS.view(state).grid[8 - int(capture[1])][3] == ""


def test_pinned_pawn_cannot_capture_en_passant():
    # Removing the two pawns from rank 5 would expose the white king to the rook.
    state = CHESS.new() | {"base": "4k3/8/8/r4pPK/8/8/8/8 w - f6 0 40"}
    CHESS.play(state, 0, "sg5")
    assert "mg5f6" not in _buttons(state)
    before = deepcopy(state)
    with pytest.raises(Invalid):
        CHESS.play(state, 0, "mg5f6")
    assert state == before


def test_en_passant_expires_after_one_reply():
    state = _opening("e2e4 a7a6 e4e5 d7d5 a2a3 b7b6")
    CHESS.play(state, 0, "se5")
    assert "me5d6" not in _buttons(state)
    assert _buttons(state)["me5e6"] == "🟢"


def test_promotion_capture_and_quiet_promotion_keep_distinct_markers():
    state = CHESS.new() | {"base": "4k2r/6P1/8/8/8/8/8/4K3 w - - 0 32"}
    CHESS.play(state, 0, "sg7")
    assert _buttons(state)["mg7h8"] == "🎯"
    assert _buttons(state)["mg7g8"] == "🟢"
    CHESS.play(state, 0, "mg7h8")
    assert set(_buttons(state)) == {"cancel", "pg7h8q", "pg7h8r", "pg7h8b", "pg7h8n"}
