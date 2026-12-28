"""Player-facing text, attribution and sealed-information checks."""

from copy import deepcopy

import pytest

from app.games.duels import BALLOON, BLUFF, CIPHER, GAMES, PAIRS, TUG, UNIQUE


def submit_code(state, number):
    player = state["turn"]
    for digit in number:
        CIPHER.play(state, player, digit)


def test_cipher_example_progress_and_undo():
    s = CIPHER.new() | {"codes": ["654", "123"]}
    assert "Код 123, попытка 142" in CIPHER.rules
    assert len(CIPHER.rules.encode("utf-16-le")) <= 390
    assert "первую цифру" in CIPHER.view(s).status
    assert "Твоих попыток пока нет" in CIPHER.secret(s, 0, "?notes")
    submit_code(s, "1")
    assert "вторую цифру" in CIPHER.view(s).status
    submit_code(s, "4")
    assert "третью цифру" in CIPHER.view(s).status
    CIPHER.play(s, 0, "undo")
    assert "вторую цифру" in CIPHER.view(s).status
    submit_code(s, "42")
    v = CIPHER.view(s)
    assert "① 142" in v.status
    assert "Одна на месте, ещё одна не там" in v.status
    assert v.grid[0] == ["①", "1", "4", "2", "│", "🟩1", "🟦1"]
    assert "123" not in str(v) and "654" not in str(v)
    assert "1 / 1" in CIPHER.secret(s, 0, "?notes")
    assert "142" not in CIPHER.secret(s, 1, "?notes")


def test_cipher_distinguishes_your_previous_try_from_latest_opponent_try():
    s = CIPHER.new() | {"codes": ["654", "123"]}
    submit_code(s, "142")
    submit_code(s, "456")
    view = CIPHER.view(s)
    assert "② 456  ·  Одна на месте, две нужно поменять местами." in view.status
    assert view.grid[1] == ["②", "4", "5", "6", "│", "🟩1", "🟦2"]
    assert view.grid[0] == ["①", "1", "4", "2", "│", "🟩1", "🟦1"]
    # Different secrets with the same evidence produce exactly the same public card.
    other = deepcopy(s)
    other["codes"] = ["465", "134"]
    assert CIPHER.view(other) == view
    assert CIPHER.secret(other, 1, "?notes") != CIPHER.secret(s, 1, "?notes")


def test_cipher_all_attempts_fit_in_private_popup_and_last_move_is_playable():
    s = CIPHER.new() | {"codes": ["654", "123"]}
    for move in ("145", "243", "316", "421", "516", "615"):
        submit_code(s, move)
        submit_code(s, move)
    submit_code(s, "123")
    v = CIPHER.view(s)
    assert "один шанс на ничью" in v.status and len(v.status) <= 220
    assert len(v.grid) == 6
    notes = CIPHER.secret(s, 0, "?notes")
    assert notes.count(" / ") == 8 and "145" in notes and "123" in notes
    assert len(notes.encode("utf-16-le")) <= 380
    submit_code(s, "654")
    assert s["result"] == 2 and "Оба угадали" in CIPHER.view(s).status


@pytest.mark.parametrize("game", GAMES, ids=lambda g: g.key)
def test_opening_is_short_and_does_not_duplicate_turn_header(game):
    s = game.new()
    v = game.view(s)
    text = "\n".join((game.title, game.summary, game.rules, v.status, *v.lines))
    assert "—" not in text and "–" not in text
    assert "Ход ①" not in v.status and "Ход ②" not in v.status
    assert len(v.status) <= 220
    assert len(game.rules) <= 330


def test_bluff_board_shows_the_pending_count_without_revealing_any_dice():
    s = BLUFF.new()
    view = BLUFF.view(s)
    BLUFF.play(s, 0, "n4")
    assert BLUFF.view(s).lines == [*view.lines, "Заявка  ·  4 × ?"]
    assert BLUFF.view(s).grid == view.grid
    BLUFF.play(s, 0, "d2")
    BLUFF.play(s, 1, "n5")
    assert BLUFF.view(s).lines[-2:] == ["Заявка  ·  4 × 2", "Заявка  ·  5 × ?"]
    BLUFF.play(s, 1, "back")
    assert BLUFF.view(s).lines == [*view.lines, "Заявка  ·  4 × 2"]


def test_contextual_instructions_appear_only_at_the_right_stage():
    s = BALLOON.new()
    for _ in range(2):
        BALLOON.play(s, 0, "pump")
    assert "Клапан" in BALLOON.view(s).status
    s = UNIQUE.new()
    for a in "123":
        UNIQUE.play(s, 0, a)
    assert "подтверди" in UNIQUE.view(s).status and "123" not in UNIQUE.view(s).status
    s = PAIRS.new()
    PAIRS.play(s, 0, "3")
    assert s["deck"][3] in PAIRS.view(s).status
    s = BLUFF.new()
    BLUFF.play(s, 0, "n10")
    assert "число на грани" in BLUFF.view(s).status
    BLUFF.play(s, 0, "d6")
    assert "Не верю!" in BLUFF.view(s).status


def test_equal_strength_leaves_flag_on_one_side():
    s = TUG.new()
    for a, b in (("5", "4"), ("1", "1")):
        TUG.play(s, 0, a)
        TUG.play(s, 1, b)
    assert s["position"] == -1 and "флаг остался на месте" in TUG.view(s).status
