"""Spatial duels, secret orders and cooperative field games."""

from app.model import Game

from . import capture, courier, dig, fake, ferry, fifth, fleet, mines, radio, stars, trail
from .training import training_move as training_move

GAMES: list[Game] = [
    fleet.GAME,
    radio.GAME,
    capture.GAME,
    courier.GAME,
    mines.GAME,
    trail.GAME,
    dig.GAME,
    ferry.GAME,
    stars.GAME,
    fifth.GAME,
    fake.GAME,
]
