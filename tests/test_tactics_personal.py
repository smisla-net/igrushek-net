"""Local two-seat privacy and phase checks. No delivery service or database."""

import json
from copy import deepcopy
from random import Random

import pytest

from app.games.tactics import (
    GAMES,
    capture,
    courier,
    dig,
    fake,
    ferry,
    field,
    fifth,
    fleet,
    mines,
    radio,
    stars,
    trail,
)
from app.games.tactics.personal import KEYS, hint
from app.model import Invalid

BOTH = (0, 1)


def actions(game, state):
    return [a for row in game.view(state).rows for _, a in row if a != "-" and not a.startswith("?")]


def test_registered_keys():
    assert KEYS == frozenset(game.key for game in GAMES)
    assert isinstance(KEYS, frozenset)


@pytest.mark.parametrize("game", GAMES, ids=lambda game: game.key)
def test_only_players_in_live_matches_can_read_hints(game):
    state = game.new()
    for outsider in (None, -1, 2, False, True, 1.0, "0"):
        with pytest.raises(Invalid):
            hint(game, state, outsider)
    for seat in BOTH:
        with pytest.raises(Invalid):
            hint(game, {**state, "result": 0}, seat)


@pytest.mark.parametrize("game", GAMES, ids=lambda game: game.key)
def test_hints_stay_short_and_read_only_through_full_matches(game):
    rng = Random(121)
    for _ in range(4):
        state = game.new()
        for _ in range(80):
            if "result" in state:
                break
            before = json.loads(json.dumps(state))
            for seat in BOTH:
                text = hint(game, state, seat)
                assert text.strip() == text and 1 <= len(text.encode("utf-16-le")) // 2 <= 220
                assert not any(s in text for s in ("<", ">", "—", "http", "callback_data"))
                assert hint(game, state, seat) == text
            assert state == before
            actor = state.get("turn")
            if actor is None:
                actor = rng.choice([p for p in BOTH if state["pending"][p] is None])
            choices = [
                a for a in actions(game, state) if a != "back" and not (a == "lie" and state["lied"])
            ]
            game.play(state, actor, rng.choice(choices))
        assert "result" in state


@pytest.mark.parametrize("module", [courier, ferry, dig, fifth])
@pytest.mark.parametrize("seat", BOTH)
def test_only_my_hint_changes_after_a_hidden_choice(module, seat):
    s = module.new()
    game = module.GAME
    partner = hint(game, s, 1 - seat)
    mine = hint(game, s, seat)
    seen = set()
    for button in actions(game, s):
        case = deepcopy(s)
        game.play(case, seat, button)
        assert hint(game, case, 1 - seat) == partner
        assert hint(game, case, seat) != mine
        seen.add(hint(game, case, seat))
    assert len(seen) == len(actions(game, s))


@pytest.mark.parametrize("seat", BOTH)
def test_only_my_fleet_and_damage_appear(seat):
    s = fleet.new()
    s["ships"][seat] = [[0, 1, 2], [12, 13], [24]]
    s["ships"][1 - seat] = [[33, 34, 35], [22, 23], [11]]
    s["shots"][1 - seat] = [0, 24]
    text = hint(fleet.GAME, s, seat)
    assert "2 из 3" in text and "А1× Б1 В1" in text and "А5×" in text
    assert not any(item in text for item in ("Е6", "Е2", "🟦", "⬜"))
    s["ships"][1 - seat] = [[0, 1, 2], [15, 16], [26]]
    s["shots"][seat] = [4, 14, 22]
    assert hint(fleet.GAME, s, seat) == text


def test_radio_maps_never_cross_roles():
    s = radio.new()
    s["mines"] = [24, 21, 22, 23, 20, 19, 18]
    s["drift"][24] = 18
    radio.play(s, 0, "n")
    a, b = (hint(radio.GAME, s, p) for p in BOTH)
    assert "💣" in a and "А5" in a and "сменить курс" in a and "А5 →" not in a
    assert "💣" not in b and "★" in b and "А5 → А4" in b
    assert hint(radio.GAME, {**s, "mines": [1, 2, 3, 4, 6, 7, 8]}, 1) == b
    s["drift"][24] = 25
    assert hint(radio.GAME, s, 0) == a
    assert "Якорей нет" in hint(radio.GAME, {**s, "power": 0}, 1)
    s.update(pos=4, course=radio.PORT)
    assert "В порт" in hint(radio.GAME, s, 1)


def test_treasure_owner_and_seeker_switch_after_discovery():
    s = trail.new()
    assert "прячешь" in hint(trail.GAME, s, 0) and "ищешь" in hint(trail.GAME, s, 1)
    trail.play(s, 0, "c2")
    trail.play(s, 1, "n")
    assert "В1" in hint(trail.GAME, s, 0)
    assert "теплее" in hint(trail.GAME, s, 0)
    for_seeker = hint(trail.GAME, s, 1)
    assert "В1" not in for_seeker
    assert hint(trail.GAME, {**s, "treasure": 23, "lied": True}, 1) == for_seeker
    trail.play(s, 0, "lie")
    assert "Обман уже использован" in hint(trail.GAME, s, 0)
    assert "холоднее" in hint(trail.GAME, s, 1)
    trail.play(s, 1, "n")
    assert "прячешь" in hint(trail.GAME, s, 1) and "ищешь" in hint(trail.GAME, s, 0)


def test_only_editor_can_preview_the_two_headlines():
    s = fake.new()
    for index, card in enumerate(fake.CARDS):
        s["cards"][0] = index
        author = hint(fake.GAME, s, 0)
        judge = hint(fake.GAME, s, 1)
        assert card.fact in author and card.fake in author
        assert card.fact not in judge and card.fake not in judge
        assert card.why not in judge and card.why not in author
    published = []
    for action in ("fact", "fake"):
        case = deepcopy(s)
        fake.play(case, 0, action)
        published.append(hint(fake.GAME, case, 1))
        assert "×2" in published[-1]
        assert "×2" not in hint(fake.GAME, {**case, "boost": [True, False]}, 1)
    assert published[0] == published[1]
    s["lies"][0] = 0
    assert fake.CARDS[-1].fake not in hint(fake.GAME, s, 0)


def test_mine_and_tomb_locations_only_when_public():
    s = mines.new()
    mines.play(s, 0, "c0")
    for p in BOTH:
        assert hint(mines.GAME, s, p) == hint(mines.GAME, {**s, "mines": []}, p)
    s = dig.new() | {"tombs": [2, 7, 13]}
    for p in BOTH:
        assert hint(dig.GAME, s, p) == hint(dig.GAME, {**s, "tombs": [3, 8, 14]}, p)
    dig.play(s, 0, "c2")
    dig.play(s, 1, "c1")
    for p in BOTH:
        msg = hint(dig.GAME, s, p)
        assert "В1" in msg and "Г2" not in msg and "Б4" not in msg


def test_fifth_only_personal_letter_and_public_stage():
    s = fifth.new()
    for seat in BOTH:
        msg = hint(fifth.GAME, s, seat)
        assert f"Буква {s['hints'][seat]}" in msg
        other = deepcopy(s)
        other["hints"][1 - seat] = "Я"
        other["target"] = "СЕКРЕТ"
        assert hint(fifth.GAME, other, seat) == msg
        assert "финале" in hint(fifth.GAME, {**s, "rounds": 3}, seat)


def test_capture_and_stars_per_seat_instructions():
    s = capture.new()
    for seat in BOTH:
        text = hint(capture.GAME, s, seat)
        assert capture.TOKENS[seat] in text
        first = actions(capture.GAME, s)[0]
        assert field.address(int(first[1:]), capture.SIZE) in text
        capture.play(s, seat, first)
    s = stars.new()
    assert "слева и справа" in hint(stars.GAME, s, 0)
    assert "сверху и снизу" in hint(stars.GAME, s, 1)
