"""The Mini surface must never act as a second source of game rules or hidden information."""

import re
from copy import deepcopy

import pytest

from app import locales
from app.catalog import GAMES
from app.games.tactics import fleet
from app.games.tactics.personal import hint as game_hint
from app.locales.tactics import translate
from app.model import Invalid
from app.play import mini_originals, mini_tactics, personal, service, ui
from app.play.mini_page import Page, callback_data
from app.play.players import Players

PAIR = Players(["Alex", "Alex"], ("🐻", "🦊"))


def display(game, state, rich=True):
    page = Page({"game": game.key, "id": "abcdefghijkl", "version": 42}, rich, PAIR)
    public = ui.board_view(game, state, PAIR)
    layout = mini_originals if game.key == "mines" else mini_tactics
    layout.render(page, public, state, "result" in state)
    return page.screen()


def actions(card):
    wires = re.findall(' data="([^"]+)"', card.text)
    buttons = [btn for row in card.keyboard.inline_keyboard for btn in row if btn.callback_data]
    data = [callback_data(wire) for wire in wires] + [btn.callback_data for btn in buttons]
    assert all(value.startswith("g:abcdefghijkl:42:") and len(value.encode()) <= 64 for value in data)
    return sorted(value.split(":")[-1] for value in data)


@pytest.mark.parametrize("lang", ["ru", "en", "zh"])
def test_last_shot_keeps_all_six_columns_and_cannot_be_replayed(lang):
    game = GAMES["fleet"]
    state = service.new_round(game, 1, vocabulary=lang)
    state["ships"][1] = [[0, 1, 2], [12, 13], [11]]
    with locales.using(lang):
        for square in (0, 1, 2, 12, 13, 11):
            game.play(state, 0, f"c{square}")
        assert state["result"] == 0
        for rich in (False, True):
            card = display(game, state, rich)
            assert not actions(card)
            assert ("Е2" if lang == "ru" else "F2") in card.text
            assert "<tr>" not in card.text
            chart = fleet.shot_chart(state, 0)
            assert len(chart) == 6 and all(len(row) == 6 for row in chart)
            assert chart[1][-1] == "☠️"


@pytest.mark.parametrize("lang", ["en", "zh"])
@pytest.mark.parametrize("key", sorted(locales.coordinates.MAPS))
def test_shared_and_private_coordinates_follow_the_invitation(lang, key):
    game = GAMES[key]
    state = service.new_round(game, 1, vocabulary=lang) | {"_animals": ["bear", "fox"], "_mini": "rich"}
    m = {
        "game": key,
        "state": state,
        "users": [1, 2],
        "names": ["Б2", "Eli"],
        "inline_id": "board",
        "replay": None,
    }
    with locales.using(lang):
        for rich in (True, False):
            card = display(game, state, rich)
            assert not re.search("[А-Яа-яЁё]", card.text)
            assert all(
                not re.search("[А-Яа-яЁё]", b.text) for row in card.keyboard.inline_keyboard for b in row
            )
        assert not re.search("[А-Яа-яЁё]", personal.tip(m, 2))
    with locales.using("ru"):
        field = ui.board_view(game, state, Players.of(m))
        assert field.coords == "latin"
        assert not re.search("[А-Е][1-6]", personal.tip(m, 1))
        if key == "radio":
            assert "F1" in personal.tip(m, 1)
        service.restart_pair(m, game)
        assert m["state"]["_axis"] == "latin"
        assert m["names"] == ["Eli", "Б2"]


@pytest.mark.parametrize("key", sorted(mini_tactics.GAMES))
@pytest.mark.parametrize("language", ["ru", "en", "zh"])
def test_tactics_surface_preserves_every_public_action(key, language):
    game = GAMES[key]
    state = game.new()
    with locales.using(language):
        assert mini_tactics.guide(key)
        for _ in range(80):
            before = deepcopy(state)
            expected = sorted(
                action for row in game.view(state).rows for _, action in row if action != "-"
            )
            rich = display(game, state)
            plain = display(game, state, False)
            assert before == state
            assert actions(rich) == actions(plain)
            if key == "fleet" and "result" not in state:
                fired = state["shots"][state["turn"]]
                expected = sorted([*expected, *(f"!shot{pos}" for pos in fired)])
            elif key == "radio" and "?radar" in expected:
                expected = sorted([*expected, "?brief"])
            assert actions(rich) == expected
            assert "<tg-button" not in plain.text and "<details>" not in rich.text
            for row in re.findall(r"<tg-button-row>(.*?)</tg-button-row>", rich.text):
                assert row.count("<tg-button ") <= 4
            if "result" in state:
                assert not expected and rich.text and plain.text
                return
            choice = next(
                a for a in expected if not a.startswith(("?", "!")) and a not in ("back", "lie")
            )
            if "turn" in state:
                game.play(state, state["turn"], choice)
            else:
                player = state["pending"].index(None)
                game.play(state, player, choice)
    pytest.fail("Expected a terminal game state")


@pytest.mark.parametrize("lang", ["ru", "en", "zh"])
def test_courier_confirms_both_deliveries_before_players_aim_for_the_next_goals(lang):
    game = GAMES["courier"]
    state = service.new_round(game, 1, vocabulary=lang) | {"goals": [24, 0]}
    with locales.using(lang):
        game.play(state, 0, "e")
        game.play(state, 1, "w")
        assert locales.msg("mini_tactics.collision") in display(game, state).text
        for first, second in (("nn", "ee"), ("ww", "ss")):
            game.play(state, 0, first)
            game.play(state, 1, second)
        assert state["scores"] == [1, 1]
        for rich in (True, False):
            text = display(game, state, rich).text
            assert locales.msg("mini_tactics.collision") not in text
            for animal, cell in zip(
                PAIR.icons, ("А1", "Д5") if lang == "ru" else ("A1", "E5"), strict=True
            ):
                assert animal + " " + locales.msg("tactics.courier.delivered_to", a=cell) in text


@pytest.mark.parametrize("lang", ["ru", "en", "zh"])
def test_ferry_uses_a_touch_row_for_each_boat_without_selling_extra_seats(lang):
    game = GAMES["ferry"]
    s = game.new() | {"space": [2, 4, 6]}
    with locales.using(lang):
        rich = display(game, s)
        rows = re.findall(r"<tg-button-row>(.*?)</tg-button-row>", rich.text)
        assert [row.count("<tg-button ") for row in rows] == [2, 3, 3]
        assert "b03" not in actions(rich)
        normal = display(game, s, False)
        for row, buttons in zip(rows, normal.keyboard.inline_keyboard[:3], strict=True):
            for button in buttons:
                assert f">{button.text}</tg-button>" in row


@pytest.mark.parametrize("lang", ["ru", "en", "zh"])
def test_fake_example_names_the_checkers_button_after_the_editor_publishes(lang):
    game = GAMES["fake"]
    s = game.new()
    with locales.using(lang):
        game.play(s, 0, "fake")
        answer = locales.msg("tactics.fake.false")
        assert answer in locales.msg("mini_examples.fake")
        assert any(
            b.text == answer for row in display(game, s, False).keyboard.inline_keyboard for b in row
        )
        game.play(s, 1, "no2")
        assert s["turn"] == 1
        assert locales.msg("tactics.fake.youre_the_writer") in translate(
            "fake", game_hint(game, s, 1), lang
        )


@pytest.mark.parametrize("key", ("courier", "dig", "ferry", "fifth"))
def test_private_ballot_is_indistinguishable_on_both_surfaces(key):
    game = GAMES[key]
    a = game.new()
    b = deepcopy(a)
    moves = [action for row in game.view(a).rows for _, action in row if action[0] not in "-?"]
    game.play(a, 0, moves[0])
    game.play(b, 0, moves[-1])
    for rich in (True, False):
        assert display(game, a, rich) == display(game, b, rich)


@pytest.mark.parametrize("lang", ["ru", "en", "zh"])
def test_trail_names_only_the_finished_hunt_at_the_role_change(lang):
    game = GAMES["trail"]
    s = service.new_round(game, 1, vocabulary=lang)
    target, other = ("Г1", "Б2") if lang == "ru" else ("D1", "B2")
    with locales.using(lang):
        assert display(game, s).text.count("<tr>") == 6
        game.play(s, 0, "c3")
        assert target not in display(game, s).text
        for step in ("w", "n", "n", "w"):
            game.play(s, 1, step)
            game.play(s, 0, "truth")
        game.play(s, 1, "e")
        assert s["phase"] == "hide" and s["owner"] == 1
        for rich in (True, False):
            assert target in display(game, s, rich).text
        game.play(s, 1, "c6")
        for rich in (True, False):
            text = display(game, s, rich).text
            assert target in text and other not in text
            assert ("Д" if lang == "ru" else "E") in text


@pytest.mark.parametrize("key", ("fleet", "radio", "trail"))
def test_private_maps_and_lies_stay_out_of_shared_messages(key):
    game = GAMES[key]
    a = game.new()
    b = game.new()
    if key == "radio":
        for state in (a, b):
            game.play(state, 0, "n")
    elif key == "trail":
        for state, spot in ((a, "c0"), (b, "c24")):
            game.play(state, 0, spot)
            game.play(state, 1, "n")
        b["lied"] = True
    for rich in (True, False):
        assert display(game, a, rich) == display(game, b, rich)
        a.update(_retired=0, result=1)
        retired = display(game, a, rich)
        assert not retired.text and not actions(retired)
        del a["_retired"], a["result"]


def test_radio_course_without_anchors_and_docking():
    game = GAMES["radio"]
    state = game.new()
    state["power"] = 0
    game.play(state, 0, "n")
    assert "anchor" not in actions(display(game, state))
    assert {"?radar", "?brief"} <= set(actions(display(game, state)))
    game.play(state, 1, "back")
    state.update(pos=4, visited=[30, 4], power=1)
    game.play(state, 0, "e")
    assert actions(display(game, state)) == ["?brief", "?radar", "back", "drift"]
    game.play(state, 1, "drift")
    assert state["result"] == 3 and not actions(display(game, state))


def test_second_lie_is_rejected_privately_without_tipping_off_the_seeker():
    game = GAMES["trail"]
    state = game.new()
    for move in ("c0", "n", "lie", "e"):
        game.play(state, state["turn"], move)
    page = display(game, state)
    assert actions(page) == ["?clue", "lie", "truth"]
    with pytest.raises(Invalid):
        game.play(state, state["turn"], "lie")
    assert display(game, state) == page


def test_fifth_secret_not_revealed_on_resignation():
    game = GAMES["fifth"]
    state = game.new()
    assert state["target"] not in display(game, state).text
    state.update(_retired=0, result=4)
    assert not display(game, state).text
