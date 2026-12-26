"""Two-player board games."""

from app.model import Game

from .boxes import BOXES
from .chess_game import CHESS
from .draughts import DRAUGHTS, GIVEAWAY, POOL
from .lines import ECHO, FIVE, FOUR, FOUR_SQUARE, GOMOKU, MISERE, TTT
from .reversi import REVERSI

GAMES: list[Game] = [
    TTT,
    FOUR_SQUARE,
    FIVE,
    GOMOKU,
    ECHO,
    MISERE,
    FOUR,
    DRAUGHTS,
    GIVEAWAY,
    POOL,
    REVERSI,
    BOXES,
    CHESS,
]
