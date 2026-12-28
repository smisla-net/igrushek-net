"""Chess keyboard with legal moves and adjudication provided by python-chess."""

import chess

from app.model import Game, Invalid, State, View

from .common import check_turn, end_note, highlight, piece_keyboard, rows_of

REASONS = {
    chess.Termination.CHECKMATE: "Мат",
    chess.Termination.STALEMATE: "Пат",
    chess.Termination.INSUFFICIENT_MATERIAL: "Недостаточно материала для мата",
    chess.Termination.SEVENTYFIVE_MOVES: "Правило 75 ходов",
    chess.Termination.FIVEFOLD_REPETITION: "Пятикратное повторение",
}
PROMOTIONS = {"q": "Ферзь", "r": "Ладья", "b": "Слон", "n": "Конь"}
CHOOSE = "Нажми свою фигуру. Активны только фигуры с ходом."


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


def _selection(board: chess.Board, selected: str) -> tuple[set[str], set[str], str]:
    """Keep both captions in sync with the markers actually on the keyboard."""
    origin = chess.BB_SQUARES[chess.parse_square(selected)]
    targets, captures = set(), set()
    for move in board.generate_legal_moves(from_mask=origin):
        target = chess.square_name(move.to_square)
        targets.add(target)
        # En passant lands on an empty square.
        if board.is_capture(move):
            captures.add(target)
    actions = []
    if targets - captures:
        actions.append("🟢 для хода")
    if captures:
        actions.append("🎯 для взятия")
    return targets, captures, f"Фигура на {selected}. Нажми {' или '.join(actions)}."


def _view(state: State) -> View:
    board = _position(state)
    cells = [piece.unicode_symbol() if (piece := board.piece_at(i)) else "" for i in chess.SQUARES_180]
    grid = rows_of(cells)
    lines = ["① Белые   ② Чёрные"]
    if state["last"]:
        lines.append(f"Ход {state['last']}")
    if "result" in state:
        status = end_note(state)
        return View(status, grid=grid, lines=[*lines, status], coords="chess")

    prefix = "Шах! " if board.is_check() else ""
    selected, promotion = state["selected"], state["promotion"]
    if promotion:
        rows = [
            [(label, "p" + promotion + piece) for piece, label in PROMOTIONS.items()],
            [("Отмена", "cancel")],
        ]
        destination = promotion[2:]
        # The move is still cancellable. Mark the proposed path without
        # replacing a captured piece until the player chooses the promotion.
        grid = highlight(cells, selected, {destination})
        prompt = f"Выбери, кем станет пешка на {destination}."
        note = f"Превращение · {selected} → {destination}"
    elif selected:
        targets, captures, prompt = _selection(board, selected)
        rows = piece_keyboard(cells, selected, targets, captures=captures)
        grid = highlight(cells, selected, targets)
        note = f"Выбрано {selected}"
        if board.ep_square is not None and chess.square_name(board.ep_square) in captures:
            row = 7 - chess.square_rank(board.ep_square)
            col = chess.square_file(board.ep_square)
            grid[row][col] = "🟩🎯"
            note += f" · {chess.square_name(board.ep_square)} (взятие на проходе)"
    else:
        sources = {chess.square_name(m.from_square) for m in board.legal_moves}
        rows = piece_keyboard(cells, selected, sources)
        if _claim(board):
            rows.append([("Заявить ничью", "claim")])
        prompt = CHOOSE
        if not state["moves"] and not state["last"]:
            prompt += "\nБелые снизу. Выбери пешку или коня, затем нажми 🟢. Поставь мат сопернику."
        note = f"Доступно фигур · {len(sources)}"
    lines.append(prefix + note)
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
            raise Invalid("Выбери свою фигуру, у которой есть ход.")
        return

    legal = {m.uci(): m for m in board.legal_moves if chess.square_name(m.from_square) == selected}
    if promotion:
        if action not in {"p" + promotion + p for p in PROMOTIONS}:
            raise Invalid("Выбери, кем станет пешка.")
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
    "Поставь мат. Нажми фигуру, чтобы увидеть ходы.",
    "① играет белыми снизу, ② чёрными. Поставь мат королю соперника. Нажми фигуру, затем 🟢 для хода "
    "или 🎯 для взятия. Для рокировки сдвинь короля на две клетки. При пате ничья.",
    _new,
    _view,
    _play,
)
