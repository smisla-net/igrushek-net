"""Player-specific board captions. Only use information visible on the shared board."""

import chess

from app.model import Game, State

from . import chess_game, draughts, lines, reversi
from .common import SIDES, square

_TARGETS = {"ttt": 3, "tttfour": 4, "tttfive": 4, "gomoku": 5, "echo": 3, "misere": 3}
_DRAUGHTS = frozenset({"draughts", "giveaway", "pool"})
KEYS: frozenset[str] = frozenset({*_TARGETS, *_DRAUGHTS, "four", "reversi", "boxes", "chess"})


def _press(s: State, seat: int) -> str:
    return "Нажми" if s["turn"] == seat else "В свой ход нажми"


def _marks(key: str, s: State, seat: int) -> str:
    count = s["board"].count(seat)
    role = f"Ты ставишь {lines.MARKS[seat]}" + (f" · на поле {count}." if count else ".")
    goal = f"Собери {_TARGETS[key]} в ряд, можно по диагонали."
    if key == "misere":
        goal = "Не ставь три своих знака в ряд, даже по диагонали."
    if key == "echo":
        queue = s["order"][seat]
        if len(queue) == 3:
            goal += f" Твой следующий ход уберёт знак с {square(queue[0], 3)}."
        else:
            goal += " Четвёртый знак заменит первый."
    return f"{role} {goal}\n{_press(s, seat)} пустую клетку «·»."


def _chess(s: State, seat: int) -> str:
    board = chess_game._position(s)
    color, king, side = ("белые", "♔", "внизу") if seat == 0 else ("чёрные", "♚", "вверху")
    king_square = chess.square_name(board.king(chess.WHITE if seat == 0 else chess.BLACK))
    position = f" {side}" if board.board_fen() == chess.STARTING_BOARD_FEN else ""
    identity = f"Твои {color} фигуры{position}. Король {king} на {king_square}."
    if s["turn"] != seat:
        action = "В свой ход нажми свою фигуру, чтобы увидеть ходы."
    elif s["promotion"]:
        action = f"Выбери, кем станет пешка на {s['promotion'][2:]}."
    elif s["selected"]:
        _, _, action = chess_game._selection(board, s["selected"])
    else:
        action = chess_game.CHOOSE
        if chess_game._claim(board):
            action += " Можно заявить ничью."
    goal = "Шах! Защити короля." if s["turn"] == seat and board.is_check() else "Поставь мат сопернику."
    return f"{identity} {goal}\n{action}"


def _checkers(key: str, s: State, seat: int) -> str:
    color = draughts._colors(s)[seat]
    token = draughts.PIECES[color]
    own = [i for i, p in enumerate(s["board"]) if p.lower() == color and i not in s["taken"]]
    if not s["last"] and len(own) == 12:
        side = "снизу" if seat == 0 else "сверху"
        pieces = f"Твои шашки {token} {side}."
    elif len(own) == 1:
        index = own[0]
        pieces = f"Осталась {draughts.PIECES[s['board'][index]]} на {square(index)}."
    else:
        kings = sum(s["board"][i].isupper() for i in own)
        pieces = f"Твои {token} · {len(own)} на поле."
        if kings:
            pieces += f" Дамок · {kings}."
    goal = (
        "Отдай все шашки или останься без ходов." if key == "giveaway" else "Оставь соперника без ходов."
    )
    if s["turn"] != seat:
        action = "В свой ход нажми шашку, затем 🟢."
    elif s["taken"]:
        action = f"Продолжай бить с {s['selected']}. Нажми 🟢. Через × прыгать нельзя."
    elif s["selected"]:
        action = f"Нажми 🟢 для хода с {s['selected']}."
    elif draughts._must_take(draughts._moves(s)):
        action = "Бить обязательно. Нажми одну из активных шашек."
    else:
        action = "Нажми шашку, затем 🟢. Шашки без ходов неактивны."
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
        return (
            f"Твои фишки {lines.DISCS[seat]} · на поле {state['board'].count(seat)}. "
            f"Собери 4 в ряд, можно по диагонали.\n{press} номер столбца. Фишка упадёт вниз."
        )
    if key == "boxes":
        count = state["owners"].count(seat)
        again = "Ещё ход! " if state["claimed"] and state["turn"] == seat else ""
        return (
            f"Твои квадраты {SIDES[seat]} · {count} из 9. Закрой больше, чем соперник.\n"
            f"{again}{press} «+» между точками. За закрытый квадрат ходишь снова."
        )
    if key == "reversi":
        n = state["board"].count(seat)
        token = reversi.DISCS[seat]
        pieces = f"Твои фишки {token} · на поле {n}."
        if state["board"].count(reversi.EMPTY) == 60:
            pieces = f"Твои две фишки {token} в центре."
        if state["passed"] and state["turn"] != seat:
            action = "У тебя нет хода. Соперник ходит ещё раз."
        elif state["passed"]:
            action = "Соперник пропускает ход. Нажми 🟢 ещё раз."
        else:
            action = f"{press} 🟢 и переверни зажатые фишки."
        return f"{pieces} К концу игры твоих фишек должно быть больше.\n{action}"
    raise ValueError(f"Unknown board game {key!r}")
