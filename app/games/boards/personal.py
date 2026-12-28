"""Player-specific board captions. Only use information visible on the shared board."""

import chess

from app.locales.resources import compose, source
from app.model import Game, State

from . import chess_game, draughts, lines, reversi
from .common import SIDES, square

_TARGETS = {"ttt": 3, "tttfour": 4, "tttfive": 4, "gomoku": 5, "echo": 3, "misere": 3}
_DRAUGHTS = frozenset({"draughts", "giveaway", "pool"})
KEYS: frozenset[str] = frozenset({*_TARGETS, *_DRAUGHTS, "four", "reversi", "boxes", "chess"})


def _press(s: State, seat: int) -> str:
    return compose("boards_personal.press") if s["turn"] == seat else compose("boards_personal.press_2")


def _marks(key: str, s: State, seat: int) -> str:
    count = s["board"].count(seat)
    role = compose("boards_personal.marks_line").format(value1=lines.MARKS[seat]) + (
        compose("boards_personal.marks_line_2").format(count=count) if count else "."
    )
    goal = compose("boards_personal.marks_line_3").format(value1=_TARGETS[key])
    if key == "misere":
        goal = source("boards.marks.avoid_three_in_a_row_2")
    if key == "echo":
        queue = s["order"][seat]
        if len(queue) == 3:
            goal += compose("boards_personal.marks_line_4").format(value1=square(queue[0], 3))
        else:
            goal += compose("boards_personal.marks")
    return compose("boards_personal.marks_line_5").format(role=role, goal=goal, value3=_press(s, seat))


def _chess(s: State, seat: int) -> str:
    board = chess_game._position(s)
    color, king, side = (
        (compose("boards_personal.chess"), "♔", compose("boards_personal.chess_2"))
        if seat == 0
        else (compose("boards_personal.chess_3"), "♚", compose("boards_personal.chess_4"))
    )
    king_square = chess.square_name(board.king(chess.WHITE if seat == 0 else chess.BLACK))
    position = f" {side}" if board.board_fen() == chess.STARTING_BOARD_FEN else ""
    identity = compose("boards_personal.chess_line").format(
        color=color, position=position, king=king, king_square=king_square
    )
    if s["turn"] != seat:
        action = source("boards.chess.on_your_turn_tap_a")
    elif s["promotion"]:
        action = compose("boards_personal.chess_line_2").format(value1=s["promotion"][2:])
    elif s["selected"]:
        _, _, action = chess_game._selection(board, s["selected"])
    else:
        action = chess_game.CHOOSE
        if chess_game._claim(board):
            action += compose("boards_personal.chess_5")
    goal = (
        compose("boards_personal.chess_6")
        if s["turn"] == seat and board.is_check()
        else source("boards.chess.checkmate_the_opposing_king")
    )
    return f"{identity} {goal}\n{action}"


def _checkers(key: str, s: State, seat: int) -> str:
    color = draughts._colors(s)[seat]
    token = draughts.PIECES[color]
    own = [i for i, p in enumerate(s["board"]) if p.lower() == color and i not in s["taken"]]
    if not s["last"] and len(own) == 12:
        side = compose("boards_personal.checkers") if seat == 0 else compose("boards_personal.checkers_2")
        pieces = compose("boards_personal.checkers_line").format(token=token, side=side)
    elif len(own) == 1:
        index = own[0]
        pieces = compose("boards_personal.checkers_line_2").format(
            value1=draughts.PIECES[s["board"][index]], value2=square(index)
        )
    else:
        kings = sum(s["board"][i].isupper() for i in own)
        pieces = compose("boards_personal.checkers_line_3").format(token=token, value2=len(own))
        if kings:
            pieces += compose("boards_personal.checkers_line_4").format(kings=kings)
    goal = (
        source("boards.draughts.lose_all_your_pieces_or")
        if key == "giveaway"
        else source("boards.draughts.leave_your_rival_no_moves")
    )
    if s["turn"] != seat:
        action = compose("boards_personal.checkers_3")
    elif s["taken"]:
        action = compose("boards_personal.checkers_line_5").format(value1=s["selected"])
    elif s["selected"]:
        action = compose("boards_personal.checkers_line_6").format(value1=s["selected"])
    elif draughts._must_take(draughts._moves(s)):
        action = compose("boards_personal.checkers_4")
    else:
        action = compose("boards_personal.checkers_5")
    return f"{pieces} {goal}\n{action}"


def hint(game: Game, state: State, seat: int) -> str:
    """Describe the given player's pieces and controls for an unfinished match."""
    key = game.key
    if key in _TARGETS:
        return _marks(key, state, seat)
    if key in _DRAUGHTS:
        return _checkers(key, state, seat)
    if key == "chess":
        return _chess(state, seat)
    press = _press(state, seat)
    if key == "four":
        return compose("boards_personal.hint_line").format(
            value1=lines.DISCS[seat], value2=state["board"].count(seat), press=press
        )
    if key == "boxes":
        count = state["owners"].count(seat)
        again = compose("boards_personal.hint") if state["claimed"] and state["turn"] == seat else ""
        return compose("boards_personal.hint_line_2").format(
            value1=SIDES[seat], count=count, again=again, press=press
        )
    if key == "reversi":
        n = state["board"].count(seat)
        token = reversi.DISCS[seat]
        pieces = compose("boards_personal.hint_line_3").format(token=token, n=n)
        if state["board"].count(reversi.EMPTY) == 60:
            pieces = compose("boards_personal.hint_line_4").format(token=token)
        if state["passed"] and state["turn"] != seat:
            action = compose("boards_personal.hint_2")
        elif state["passed"]:
            action = compose("boards_personal.hint_3")
        else:
            action = compose("boards_personal.hint_line_5").format(press=press)
        return compose("boards_personal.hint_line_6").format(pieces=pieces, action=action)
    raise ValueError(f"Unknown board game {key!r}")
