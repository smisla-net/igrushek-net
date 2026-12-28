"""Minesweeper board, shared annotations, old games and training. No external services."""

import json
from copy import deepcopy

import pytest

from app.catalog import train
from app.games.tactics import field, mines, personal, training_move
from app.model import Invalid


def tap(state, action):
    assert action in {a for row in mines.view(state).rows for _, a in row}
    before = deepcopy(state)
    mines.play(state, state["turn"], action)
    assert state == json.loads(json.dumps(state))
    if before.get("flag_mode") or action == "flag":
        assert all(state[k] == before[k] for k in ("turn", "open", "mines", "scores", "log"))


def flag(state, index):
    tap(state, "flag")
    tap(state, f"c{index}")
    assert not state["flag_mode"]


def reject(state, player, action):
    before = deepcopy(state)
    with pytest.raises(Invalid):
        mines.play(state, player, action)
    assert state == before


def options(state):
    return [a for row in mines.view(state).rows for _, a in row if a != "-"]


def test_board_and_buttons_distinguish_hidden_empty_numbers_and_flags():
    s = mines.new()
    board = mines.view(s)
    assert board.coords == "ru"
    assert board.grid == [["·"] * 6] * 6
    assert board.rows[0] == [("·", f"c{i}") for i in range(6)]
    s.update(open=[0, 1, 2], mines=[2, 9, 15, 23, 26, 35], flags=[3])
    board = mines.view(s)
    assert board.grid[0] == ["", "1", "💥", "🚩", "·", "·"]
    assert board.rows[0] == [
        ("\u2800", "-"),
        ("1", "-"),
        ("💥", "-"),
        ("🚩", "-"),
        ("·", "c4"),
        ("·", "c5"),
    ]
    assert "число" in board.status
    tap(s, "flag")
    board = mines.view(s)
    assert board.rows[0][3] == ("🚩", "c3")
    assert board.rows[0][0] == ("\u2800", "-")
    assert "🚩" in board.lines[0] and "Отмена" in board.status
    assert "Отмена" in personal.hint(mines.GAME, s, 0)
    assert "Соперник" in personal.hint(mines.GAME, s, 1)


def test_flag_place_remove_cancel_and_first_move(monkeypatch):
    s = mines.new()
    original = deepcopy(s)
    tap(s, "flag")
    reject(s, 1, "c1")
    reject(s, 0, "flag")
    tap(s, "cancel")
    assert s == original
    flag(s, 0)
    assert s["flags"] == [0] and not s["mines"]
    reject(s, 0, "c0")
    reject(s, 1, "flag")
    reject(s, 0, "cancel")
    flag(s, 0)
    assert s == original
    flag(s, 1)

    def deal(population, count):
        assert 0 not in population and 1 in population and count == 6
        return [1, 8, 15, 20, 25, 30]

    monkeypatch.setattr(field.RNG, "sample", deal)
    tap(s, "c0")
    assert s["scores"] == [1, 0] and s["turn"] == 1
    assert s["flags"] == [1] and mines.view(s).grid[0][1] == "🚩"
    flag(s, 1)
    tap(s, "c1")
    assert s["scores"] == [1, -2] and s["turn"] == 0


def test_flood_does_not_open_marked_neighbor(monkeypatch):
    monkeypatch.setattr(field.RNG, "sample", lambda *_: list(range(30, 36)))
    s = mines.new()
    flag(s, 7)
    tap(s, "c0")
    assert len(s["open"]) == 29 and 7 not in s["open"]
    assert s["scores"] == [1, 0] and "result" not in s
    assert mines.view(s).grid[1][1] == "🚩"
    flag(s, 7)
    tap(s, "c7")
    assert s["result"] == 2 and s["scores"] == [1, 1]
    assert not mines.view(s).rows and mines.view(s).grid[-1] == ["💣"] * 6
    reject(s, s["turn"], "flag")


def test_marks_do_not_disclose_hidden_mines_or_change_existing_numbers():
    a = mines.new() | {"open": [0], "mines": [1, 10, 12, 14, 16, 18]}
    b = {**a, "mines": [6, 19, 21, 23, 25, 27]}
    for action in ("flag", "c1", "flag", "c6", "flag", "c1"):
        for s in (a, b):
            tap(s, action)
        assert mines.view(a) == mines.view(b)
        for p in (0, 1):
            assert personal.hint(mines.GAME, a, p) == personal.hint(mines.GAME, b, p)


def test_flag_limit_never_blocks_last_open_button():
    s = mines.new()
    for i in range(6):
        flag(s, i)
    tap(s, "flag")
    assert set(options(s)) == {"cancel", *(f"c{i}" for i in range(6))}
    assert "Лимит" in personal.hint(mines.GAME, s, 0)
    reject(s, 0, "c7")
    tap(s, "c2")
    assert s["flags"] == [0, 1, 3, 4, 5]
    # The last available tap can remove the only unmarked square. Free the
    # oldest flag independently of whether the remaining mine is under it.
    for last_mine in (34, 35):
        s = mines.new() | {"open": list(range(33)), "mines": [0, 1, 2, 3, 4, last_mine]}
        flag(s, 35)
        flag(s, 34)
        tap(s, "flag")
        reject(s, 0, "c33")
        tap(s, "cancel")
        tap(s, "c33")
        assert s["flags"] == [34] and "Е6" in s["log"]
        assert 35 not in s["open"] and "c35" in options(s) and "result" not in s
        tap(s, "c35")
        assert "result" in s


def test_legacy_match_and_open_cell_stay_valid():
    s = {"turn": 1, "open": [0], "mines": [1, 10, 20, 27, 31, 33], "scores": [1, 0], "log": "А1"}
    assert mines.view(s).rows[0][0] == ("1", "-")
    assert personal.hint(mines.GAME, s, 1)
    tap(s, "flag")
    reject(s, 1, "c0")
    tap(s, "c1")
    assert s["turn"] == 1
    tap(s, "c7")
    assert s["turn"] == 0 and s["scores"] == [1, 1]


def test_training_only_opens_cells_and_treats_flags_as_guesses(monkeypatch):
    # А1 is 1. Б1 already exploded. The other two neighbors are safe,
    # even if a human has marked one of them. Only Б2 is playable.
    s = mines.new() | {"turn": 1, "open": [0, 1], "mines": [1, 10, 20, 27, 31, 33], "flags": [6]}
    assert training_move("mines", s, options(s)) == "c7"
    train(mines.GAME, s)
    assert 7 in s["open"] and s["turn"] == 0 and s["flags"] == [6]
    assert not s["flag_mode"]
    # No number implies a safe move: a flag is not a confirmed bomb.
    monkeypatch.setattr(field.RNG, "choice", lambda choices: choices[0])
    s = mines.new() | {"turn": 1, "open": [0], "mines": [1, 10, 20, 27, 31, 33], "flags": [1]}
    assert training_move("mines", s, options(s)) not in ("flag", "c1", "c6", "c7")
    tap(s, "flag")
    assert training_move("mines", s, options(s)) == "cancel"


def test_mines_summary_distinguishes_visible_and_detonated_mines():
    s = mines.new()
    s.update(open=[0, 1, 2], mines=[2, 9, 15, 23, 26, 35])
    live = mines.view(s)
    assert "Скрыто мин   5" in live.lines
    assert "Открыто безопасных   2/30" in live.lines
    s.update(open=sorted(mines.ALL - set(s["mines"]) | {2}), result=0)
    final = mines.view(s)
    assert "Взорвалось мин   1/6" in final.lines
    assert "Открыто безопасных   30/30" in final.lines
    assert "Скрыто" not in str(final.lines)
