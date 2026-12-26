"""Quick duels and language games. No callbacks or player identities are stored here."""

from app.model import Game

from .extra import BALLOON, UNIQUE
from .puzzles import CIPHER, NIM, PAIRS
from .simultaneous import AUCTION, BULLETS, ELEMENTS, RPS, TUG
from .table import BLUFF, TWENTY
from .trainer import order_training as order_training
from .words import CLUE_GAME, KEYS, LETTERS, WAVE

GAMES: list[Game] = [
    RPS,
    WAVE,
    KEYS,
    BULLETS,
    AUCTION,
    TUG,
    CIPHER,
    ELEMENTS,
    LETTERS,
    PAIRS,
    NIM,
    BLUFF,
    CLUE_GAME,
    TWENTY,
    UNIQUE,
    BALLOON,
]
