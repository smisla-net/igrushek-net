"""A synthetic tap must be legal even when the opening deal changes."""

from app.catalog import GAMES
from app.play import drafts
from tools.load_games import first_button


def test_twenty_always_accepts_the_benchmark_move():
    game = GAMES["twenty"]
    state = game.new()
    state["hands"][0] = ["Т♠", "К♥"]
    assert first_button(game, state) == "stand"
    game.play(state, 0, "stand")


def test_wave_skips_words_already_on_the_board():
    game = GAMES["wave"]
    state = game.new() | {"pair": ["вода", "снег"]}
    command = first_button(game, state)
    answer, _ = drafts.edit(game, state, 0, command)
    game.play(state, 0, answer)
