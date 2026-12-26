"""Shared-board puzzles adapted for two players."""

from app.model import Game

from .merge import MERGE
from .pipes import PIPES
from .slide import SLIDE
from .snake import SNAKE
from .sudoku import SUDOKU

GAMES: list[Game] = [SLIDE, SUDOKU, SNAKE, MERGE, PIPES]
