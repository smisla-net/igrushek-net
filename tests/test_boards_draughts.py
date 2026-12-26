"""Russian draughts and giveaway use the same mandatory-capture rules."""

import json
from copy import deepcopy

import pytest

from app.games.boards import GAMES
from app.model import Invalid


@pytest.fixture(params=["draughts", "giveaway"])
def game(request):
    return next(g for g in GAMES if g.key == request.param)


def index(name):
    return 8 * (8 - int(name[1])) + ord(name[0]) - ord("a")


def position(game, **pieces):
    board = ["."] * 64
    for piece, fields in pieces.items():
        for field in fields.split():
            board[index(field)] = piece
    return {**game.new(), "board": board}


def actions(game, state):
    return {a for row in game.view(state).rows for _, a in row if a != "-"}


def reject(game, state, action, player=None):
    before = deepcopy(state)
    with pytest.raises(Invalid):
        game.play(state, state["turn"] if player is None else player, action)
    assert state == before


def play(game, state, sequence):
    for move in sequence.split():
        if not state["selected"]:
            select = "s" + move[:2]
            assert select in actions(game, state)
            game.play(state, state["turn"], select)
        assert "m" + move in actions(game, state)
        game.play(state, state["turn"], "m" + move)
        assert json.loads(json.dumps(state)) == state


def test_opening_and_compulsory_capture(game):
    state = game.new()
    assert actions(game, state) == {"sa3", "sc3", "se3", "sg3"}
    game.play(state, 0, "sc3")
    assert actions(game, state) == {"mc3b4", "mc3d4", "cancel"}
    reject(game, state, "mc3a5")
    reject(game, state, "ma3b4")
    game.play(state, 0, "cancel")
    assert state == game.new()
    play(game, state, "e3d4 d6c5 f2e3 f6g5 c3b4 g5h4")
    assert actions(game, state) == {"sb4"}
    reject(game, state, "sg3")
    play(game, state, "b4d6 h4f2 e1g3 c7e5 e5c3 c3e1 e1h4")
    assert state["board"][index("h4")] == "B"


def test_men_can_capture_backwards_and_need_not_maximize(game):
    state = position(game, w="c3", b="b2 d4 f6")
    game.play(state, 0, "sc3")
    assert actions(game, state) == {"mc3a1", "mc3e5", "cancel"}
    reject(game, state, "mc3b4")
    play(game, state, "c3a1")
    assert state["turn"] == 1 and state["board"][index("a1")] == "w"


def test_forced_continuation_and_crowning_mid_jump(game):
    state = position(game, w="b6 a1", b="c7 f6")
    play(game, state, "b6d8")
    assert state["turn"] == 0 and state["board"][index("d8")] == "W"
    assert actions(game, state) == {"md8g5", "md8h4"}
    reject(game, state, "cancel")
    reject(game, state, "sa1")
    reject(game, state, "md8g5", player=1)
    reject(game, state, "md8e7")
    play(game, state, "d8h4")
    assert state["result"] == int(game.key == "giveaway")
    assert state["board"].count("b") == 0
    assert not actions(game, state)
    reject(game, state, "sh4")


def test_king_landing_that_continues_capture_is_obligatory(game):
    state = position(game, W="a1", b="c3 e3")
    game.play(state, 0, "sa1")
    assert actions(game, state) == {"ma1d4", "cancel"}
    reject(game, state, "ma1e5")
    play(game, state, "a1d4 d4g1")
    assert state["result"] == int(game.key == "giveaway")


def test_taken_piece_blocks_return_path(game):
    state = position(game, W="c3", b="b2 d4")
    play(game, state, "c3e5")
    assert state["turn"] == 1
    assert state["board"][index("b2")] == "b"
    assert state["board"][index("d4")] == "."
    assert "result" not in state


def test_blocked_side_wins_only_in_giveaway(game):
    state = position(game, w="b2 c1 h2", b="a3")
    play(game, state, "h2g3")
    assert state["result"] == int(game.key == "giveaway")


def test_repetition_includes_side_to_move(game):
    state = position(game, W="a1", B="h6")
    cycle = "a1b2 h6g5 b2a1 g5h6 "
    play(game, state, cycle)
    assert "result" not in state
    play(game, state, cycle)
    assert state["result"] == 2


def test_king_endgame_limit(game):
    state = position(game, W="a1", B="h6")
    state.update(quiet=9, stable=9)
    play(game, state, "a1b2")
    if game.key == "giveaway":
        assert "result" not in state
        state.update(quiet=29)
        play(game, state, "h6g5")
    assert state["result"] == 2


@pytest.mark.parametrize("key", ["draughts", "giveaway", "pool"])
def test_full_match_from_start_to_last_capture(key):
    game = next(g for g in GAMES if g.key == key)
    state = game.new()
    play(
        game,
        state,
        (
            "e3f4 d6c5 f2e3 e7d6 a3b4 c5a3 f4g5 f6h4 h4f2 f2d4 c3e5 d6f4 d2e3 f4d2 e1c3 "
            "h6g5 g1f2 g5f4 h2g3 f4h2 f2g3 h2f4 c3b4 a3c5 c1d2 c7d6 d2c3 f4e3 c3b4 c5a3 a3c1 a1b2 c1a3"
        ),
    )
    assert state["result"] == int(key != "giveaway")
    assert ("b" if key == "pool" else "w") not in "".join(state["board"]).lower()


@pytest.mark.parametrize(
    "pieces,field,limit",
    [
        ({"W": "a3 c1 e1", "B": "h8"}, "road", 5),
        ({"W": "a3 c1 e1", "B": "h6"}, "chase", 15),
    ],
)
def test_single_king_defense(pieces, field, limit):
    game = next(g for g in GAMES if g.key == "draughts")
    state = position(game, **pieces)
    state[field] = limit - 1
    play(game, state, "a3b4")
    assert state["result"] == 2
    assert state[field] == limit


@pytest.fixture
def pool():
    return next(g for g in GAMES if g.key == "pool")


def test_pool_black_opens_and_moves_upward(pool):
    state = pool.new()
    initial = pool.view(state)
    assert initial.grid[5][0] == "⚫" and initial.grid[2][1] == "⚪"
    assert actions(pool, state) == {"sa3", "sc3", "se3", "sg3"}
    play(pool, state, "c3d4 b6a5 d4e5")
    assert actions(pool, state) == {"sd6", "sf6"}
    reject(pool, state, "sa5")
    play(pool, state, "d6f4")
    assert state["board"][index("e5")] == "."


def test_pool_pass_through_king_row_as_man(pool):
    state = position(pool, b="b6", w="c7 e7")
    play(pool, state, "b6d8")
    assert state["board"][index("d8")] == "b"
    assert actions(pool, state) == {"md8f6"}
    reject(pool, state, "md8h4")
    reject(pool, state, "cancel")
    play(pool, state, "d8f6")
    assert state["board"][index("f6")] == "b"
    assert state["result"] == 0


def test_pool_crowning_ends_sequence_before_long_jump(pool):
    state = position(pool, b="b6", w="c7 f6")
    play(pool, state, "b6d8")
    assert state["turn"] == 1
    assert state["board"][index("d8")] == "B"
    assert state["board"][index("f6")] == "w"
    reject(pool, state, "md8h4", player=0)


def test_pool_flying_king_and_alternate_captures(pool):
    state = position(pool, B="c3", w="b2 e5 g7")
    pool.play(state, 0, "sc3")
    assert actions(pool, state) == {"mc3a1", "mc3f6", "cancel"}
    play(pool, state, "c3f6 f6h8")
    assert state["turn"] == 1
    assert state["board"][index("h8")] == "B"


@pytest.mark.parametrize(
    "pieces,field,limit",
    [
        ({"B": "h6", "W": "a3 c1 e1"}, "chase", 13),
        ({"B": "a3 c1 e1", "W": "h8"}, "road", 5),
        ({"B": "a3", "W": "h8"}, "stable", 60),
    ],
)
def test_pool_endgame_counts(pool, pieces, field, limit):
    state = position(pool, **pieces)
    state[field] = limit - 1
    play(pool, state, "h6g5" if field == "chase" else "a3b4")
    assert state["result"] == 2


def test_original_saved_game_keeps_white_as_first_player(game):
    state = game.new()
    state.pop("colors", None)
    assert game.view(state).grid[5][0] == "⚪"
    play(game, state, "e3d4 d6c5")
    assert state["turn"] == 0


def test_pool_leaving_long_diagonal_resets_short_count(pool):
    state = position(pool, B="d4", W="a3 c1 e1")
    state.update(road=4, chase=6)
    play(pool, state, "d4e3")
    assert "result" not in state
    assert state["road"] == 0 and state["chase"] == 7
