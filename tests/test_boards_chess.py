"""Chess action flow, special moves, adjudication, and JSON reloads."""

import json
from copy import deepcopy

import chess
import pytest

from app.games.boards import GAMES
from app.model import Invalid


@pytest.fixture
def game():
    return next(g for g in GAMES if g.key == "chess")


def options(game, state):
    return {a for row in game.view(state).rows for _, a in row if a != "-"}


def press(game, state, action):
    before = deepcopy(state)
    assert action in options(game, state)
    assert state == before
    game.play(state, state["turn"], action)
    assert json.loads(json.dumps(state)) == state


def reject(game, state, action, player=None):
    before = deepcopy(state)
    with pytest.raises(Invalid):
        game.play(state, state["turn"] if player is None else player, action)
    assert state == before


def moves(game, state, steps):
    for step in steps.split():
        press(game, state, "s" + step[:2])
        press(game, state, "m" + step[:4])
        if len(step) == 5:
            press(game, state, "p" + step)


def position(game, fen):
    return {**game.new(), "base": fen, "turn": int(chess.Board(fen).turn == chess.BLACK)}


def test_selection_and_illegal_moves(game):
    state = game.new()
    reject(game, state, "se7")
    reject(game, state, "sa1")
    reject(game, state, "me2e4")
    reject(game, state, "cancel")
    reject(game, state, "claim")
    press(game, state, "se2")
    assert options(game, state) == {"me2e3", "me2e4", "cancel"}
    reject(game, state, "me2e5")
    reject(game, state, "md2d4")
    reject(game, state, "me2e4", player=1)
    reject(game, state, "pe2e4q")
    press(game, state, "cancel")
    assert state == game.new()


def test_fools_mate(game):
    state = game.new()
    moves(game, state, "f2f3 e7e5 g2g4 d8h4")
    assert state["result"] == 1
    assert "мат" in game.view(state).status.lower()
    assert not options(game, state)
    reject(game, state, "se1")


def test_check_and_pinned_piece(game):
    state = game.new()
    moves(game, state, "e2e4 d7d5 f1b5")
    assert "шах" in game.view(state).status.lower()
    reject(game, state, "sh7")
    moves(game, state, "b8c6")
    moves(game, state, "a2a3")
    assert "sc6" not in options(game, state)


def test_castling(game):
    state = game.new()
    moves(game, state, "e2e4 e7e5 g1f3 b8c6 f1c4 g8f6 e1g1")
    row = game.view(state).grid[-1]
    assert row[4:] == ["", "♖", "♔", ""]
    state = position(game, "4kr2/8/8/8/8/8/8/R3K2R w KQ - 0 1")
    press(game, state, "se1")
    assert "me1c1" in options(game, state)
    reject(game, state, "me1g1")


def test_en_passant(game):
    state = game.new()
    moves(game, state, "e2e4 a7a6 e4e5 d7d5 e5d6")
    grid = game.view(state).grid
    assert grid[2][3] == "♙" and grid[3][3:5] == ["", ""]


@pytest.mark.parametrize("piece,symbol", [("q", "♕"), ("r", "♖"), ("b", "♗"), ("n", "♘")])
def test_promotion(game, piece, symbol):
    state = position(game, "7k/P7/8/8/8/8/8/4K3 w - - 0 1")
    before = deepcopy(state)
    moves(game, state, "a7a8")
    assert state["turn"] == 0
    assert options(game, state) == {"cancel", "pa7a8q", "pa7a8r", "pa7a8b", "pa7a8n"}
    reject(game, state, "pa7a8k")
    reject(game, state, "pa7b8q")
    reject(game, state, "pa7a8q", player=1)
    press(game, state, "cancel")
    assert state == before
    moves(game, state, "a7a8" + piece)
    assert game.view(state).grid[0][0] == symbol
    assert state["turn"] == 1
    if piece in "bn":
        assert state["result"] == 2


def test_stalemate(game):
    state = position(game, "7k/5K2/8/6Q1/8/8/8/8 w - - 0 1")
    moves(game, state, "g5g6")
    assert state["result"] == 2
    assert "пат" in game.view(state).status.lower()


def test_threefold_claim_and_automatic_fivefold(game):
    state = game.new()
    cycle = "g1f3 g8f6 f3g1 f6g8 "
    moves(game, state, cycle + "g1f3 g8f6 f3g1")
    claimable = deepcopy(state)
    press(game, claimable, "claim")
    assert claimable["result"] == 2
    moves(game, state, "f6g8")
    assert "claim" in options(game, state)
    moves(game, state, cycle * 2)
    assert state["result"] == 2


def test_fifty_and_seventy_five_moves(game):
    state = position(game, "4k3/8/8/8/8/8/8/R3K3 w - - 99 52")
    press(game, state, "claim")
    assert state["result"] == 2
    state = position(game, "4k3/8/8/8/8/8/8/R3K3 w - - 149 80")
    moves(game, state, "a1a2")
    assert state["result"] == 2
