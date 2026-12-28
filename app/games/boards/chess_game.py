"""Chess keyboard with legal moves and adjudication provided by python-chess."""

import chess

from app.locales.resources import compose, source
from app.model import Game, Invalid, State, View

from .common import check_turn, end_note, highlight, piece_keyboard, rows_of

REASONS = {
    chess.Termination.CHECKMATE: source("boards.chess.checkmate"),
    chess.Termination.STALEMATE: source("boards.chess.stalemate"),
    chess.Termination.INSUFFICIENT_MATERIAL: source("boards.chess.insufficient_material_for_mate"),
    chess.Termination.SEVENTYFIVE_MOVES: compose("boards_chess_game.reasons"),
    chess.Termination.FIVEFOLD_REPETITION: source("boards.chess.fivefold_repetition"),
}
PROMOTIONS = {
    "q": source("boards.chess.queen"),
    "r": source("boards.chess.rook"),
    "b": source("boards.chess.bishop"),
    "n": source("boards.chess.knight"),
}
CHOOSE = compose("boards_chess_game.choose")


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
        return compose("boards_chess_game.claim")
    if board.can_claim_threefold_repetition():
        return source("boards.common.threefold_repetition")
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
        actions.append(compose("boards_chess_game.selection"))
    if captures:
        actions.append(compose("boards_chess_game.selection_2"))
    return (
        targets,
        captures,
        compose("boards_chess_game.selection_line").format(
            selected=selected, value2=compose("boards_chess_game.or").join(actions)
        ),
    )


def _view(state: State) -> View:
    board = _position(state)
    cells = [piece.unicode_symbol() if (piece := board.piece_at(i)) else "" for i in chess.SQUARES_180]
    grid = rows_of(cells)
    lines = [source("boards.chess.white_black")]
    if state["last"]:
        lines.append(compose("boards_chess_game.view_line").format(value1=state["last"]))
    if "result" in state:
        status = end_note(state)
        return View(status, grid=grid, lines=[*lines, status], coords="chess")

    prefix = compose("boards_chess_game.view") if board.is_check() else ""
    selected, promotion = state["selected"], state["promotion"]
    if promotion:
        rows = [
            [(label, "p" + promotion + piece) for piece, label in PROMOTIONS.items()],
            [(source("boards.common.cancel"), "cancel")],
        ]
        destination = promotion[2:]
        # The move is still cancellable. Mark the proposed path without
        # replacing a captured piece until the player chooses the promotion.
        grid = highlight(cells, selected, {destination})
        prompt = compose("boards_chess_game.view_line_2").format(destination=destination)
        note = compose("boards_chess_game.view_line_3").format(selected=selected, destination=destination)
    elif selected:
        targets, captures, prompt = _selection(board, selected)
        rows = piece_keyboard(cells, selected, targets, captures=captures)
        grid = highlight(cells, selected, targets)
        note = compose("boards_chess_game.view_line_4").format(selected=selected)
        if board.ep_square is not None and chess.square_name(board.ep_square) in captures:
            row = 7 - chess.square_rank(board.ep_square)
            col = chess.square_file(board.ep_square)
            grid[row][col] = "🟩🎯"
            note += compose("boards_chess_game.view_line_5").format(
                value1=chess.square_name(board.ep_square)
            )
    else:
        sources = {chess.square_name(m.from_square) for m in board.legal_moves}
        rows = piece_keyboard(cells, selected, sources)
        if _claim(board):
            rows.append([(source("boards.chess.claim_draw"), "claim")])
        prompt = CHOOSE
        if not state["moves"] and not state["last"]:
            prompt += compose("boards_chess_game.view_2")
        note = compose("boards_chess_game.view_line_6").format(value1=len(sources))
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
                raise Invalid(source("boards.chess.you_cannot_claim_a_draw"))
            state.update(result=2, reason=reason)
        elif action in {"s" + chess.square_name(m.from_square) for m in board.legal_moves}:
            state["selected"] = action[1:]
        else:
            raise Invalid(source("boards.chess.choose_one_of_your_pieces"))
        return

    legal = {m.uci(): m for m in board.legal_moves if chess.square_name(m.from_square) == selected}
    if promotion:
        if action not in {"p" + promotion + p for p in PROMOTIONS}:
            raise Invalid(source("boards.chess.choose_a_promotion_piece"))
    elif action not in {"m" + uci[:4] for uci in legal}:
        raise Invalid(source("boards.chess.that_piece_cannot_move_there"))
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
    source("games.boards.chess.title"),
    "♟️",
    "board",
    source("games.boards.chess.summary"),
    source("games.boards.chess.rules"),
    _new,
    _view,
    _play,
)
