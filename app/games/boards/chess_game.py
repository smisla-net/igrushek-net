"""Chess keyboard with legal moves and adjudication provided by python-chess."""

import chess

from app.model import Game, Invalid, State, View

from .common import SIDES, check_turn, end_note, highlight, outcome, piece_keyboard, rows_of

REASONS = {
    chess.Termination.CHECKMATE: "Мат",
    chess.Termination.STALEMATE: "Пат",
    chess.Termination.INSUFFICIENT_MATERIAL: "Недостаточно материала для мата",
    chess.Termination.SEVENTYFIVE_MOVES: "Правило 75 ходов",
    chess.Termination.FIVEFOLD_REPETITION: "Пятикратное повторение",
}
PROMOTIONS = {"q": "Ферзь", "r": "Ладья", "b": "Слон", "n": "Конь"}


def _new() -> State:
    return {
        "base": chess.STARTING_FEN,
        "moves": [],
        "turn": 0,
        "selected": "",
        "promotion": "",
        "last": "",
    }


def _position(state: State) -> chess.Board:
    # The FEN alone would lose repetitions. Keep the reversible suffix, at most
    # 150 half-moves before an automatic draw, even in long games.
    board = chess.Board(state["base"])
    for uci in state["moves"]:
        board.push(chess.Move.from_uci(uci))
    return board


def _claim(board: chess.Board) -> str:
    if board.can_claim_fifty_moves():
        return "Правило 50 ходов"
    if board.can_claim_threefold_repetition():
        return "Троекратное повторение"
    return ""


def _view(state: State) -> View:
    board = _position(state)
    cells = [piece.unicode_symbol() if (piece := board.piece_at(i)) else "" for i in chess.SQUARES_180]
    grid = rows_of(cells)
    lines = ["① Белые   ② Чёрные"]
    if state["last"]:
        lines.append(f"Ход {state['last']}")
    if "result" in state:
        status = f"{outcome(state)} · {end_note(state)}"
        return View(status, grid=grid, lines=[*lines, end_note(state)], coords="chess")

    prefix = "Шах! " if board.is_check() else ""
    prefix += f"Ход {SIDES[state['turn']]} · "
    selected, promotion = state["selected"], state["promotion"]
    if promotion:
        rows = [
            [(label, "p" + promotion + piece) for piece, label in PROMOTIONS.items()],
            [("Отменить выбор", "cancel")],
        ]
        prompt = f"Превращение на {promotion[2:]} · Выберите фигуру"
    elif selected:
        # A capture can land on an empty square (en passant).
        origin = chess.BB_SQUARES[chess.parse_square(selected)]
        targets, captures = set(), set()
        for move in board.generate_legal_moves(from_mask=origin):
            target = chess.square_name(move.to_square)
            targets.add(target)
            if board.is_capture(move):
                captures.add(target)
        rows = piece_keyboard(cells, selected, targets, captures=captures)
        grid = highlight(cells, selected, targets)
        prompt = f"С {selected} на 🟢 или 🎯 для взятия"
    else:
        sources = {chess.square_name(m.from_square) for m in board.legal_moves}
        rows = piece_keyboard(cells, selected, sources)
        if _claim(board):
            rows.append([("Заявить ничью", "claim")])
        prompt = "Выберите фигуру"
    lines.append(prefix + (f"Выбрано {selected}" if selected else prompt))
    return View(prefix + prompt, rows, grid, lines, coords="chess")


def _play(state: State, player: int, action: str) -> None:
    check_turn(state, player, action)
    selected, promotion = state["selected"], state["promotion"]
    if selected and action == "cancel":
        state.update(selected="", promotion="")
        return

    board = _position(state)
    if not selected:
        if action == "claim":
            reason = _claim(board)
            if not reason:
                raise Invalid("Сейчас нельзя заявить ничью.")
            state.update(result=2, reason=reason)
        elif action in {"s" + chess.square_name(m.from_square) for m in board.legal_moves}:
            state["selected"] = action[1:]
        else:
            raise Invalid("Выберите свою фигуру, у которой есть ход.")
        return

    legal = {m.uci(): m for m in board.legal_moves if chess.square_name(m.from_square) == selected}
    if promotion:
        if action not in {"p" + promotion + p for p in PROMOTIONS}:
            raise Invalid("Выберите фигуру для превращения пешки.")
    elif action not in {"m" + uci[:4] for uci in legal}:
        raise Invalid("Этой фигурой так ходить нельзя.")
    elif action[1:] not in legal:
        state["promotion"] = action[1:]
        return

    move = legal[action[1:]]
    irreversible = board.is_irreversible(move)
    last = board.san(move)
    board.push(move)
    if irreversible:
        state.update(base=board.fen(), moves=[])
    else:
        state["moves"].append(move.uci())
    state.update(turn=1 - player, selected="", promotion="", last=last)
    result = board.outcome()
    if result:
        winner = 2 if result.winner is None else int(result.winner == chess.BLACK)
        state.update(result=winner, reason=REASONS[result.termination])


CHESS = Game(
    "chess",
    "Шахматы",
    "♟️",
    "board",
    "Поставьте мат. Доступные ходы подсвечиваются после выбора фигуры.",
    "① играет белыми снизу, ② чёрными. Нажмите фигуру, затем 🟢 для хода или 🎯 для взятия. "
    "Для рокировки переместите короля на две клетки. При превращении выберите фигуру. Мат приносит "
    "победу. Пат и нехватка материала дают ничью. При третьем повторении или по правилу 50 ходов "
    "ничью можно заявить, в том числе за ход до её наступления. При пятом повторении или после "
    "75 ходов без взятий и движения пешек ничья автоматическая.",
    _new,
    _view,
    _play,
)
