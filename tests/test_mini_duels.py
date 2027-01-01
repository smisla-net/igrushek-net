"""Small duels must communicate each phase without leaking the next choice."""

import re
from copy import deepcopy

import pytest

from app import locales
from app.catalog import GAMES
from app.model import Invalid
from app.play import mini, mini_duels, personal


def _cards(key, state, layout="rich"):
    match = {
        "id": "abcdefghijkl",
        "game": key,
        "state": state | {"_mini": layout, "_animals": ["bear", "fox"]},
        "names": ["Alex", "Alex"],
        "users": [1, 2],
        "version": 4,
    }
    return tuple(mini.render(match, "gamebot", fallback=native) for native in (False, True))


@pytest.mark.parametrize("lang", ("ru", "en", "zh"))
@pytest.mark.parametrize("key", ("rps", "elements"))
@pytest.mark.parametrize("seat", (0, 1))
def test_counter_tip_uses_only_the_previous_round_and_fits_one_alert(lang, key, seat):
    game = GAMES[key]
    icons = {
        action: label.split()[0]
        for row in game.view(game.new()).rows
        for label, action in row
        if action.isdigit()
    }
    match = {
        "game": key,
        "users": [1, 2],
        "names": ["Alex", "Alex"],
        "inline_id": "deck",
        "id": "abcdefghijkl",
    }
    with locales.using(lang):
        for last, icon in icons.items():
            state = game.new() | {"_animals": ["bear", "fox"], "_mini": "rich"}
            match["state"] = state
            for _ in range(3):
                game.play(state, seat, last)
                game.play(state, 1 - seat, last)
            text = personal.tip(match, seat + 1)
            assert len(text.encode("utf-16-le")) <= 390
            assert lang == "ru" or not re.search("[а-яё]", text, re.IGNORECASE)
            assert icon in text.splitlines()[1]
            for choice, reply in icons.items():
                trial = deepcopy(state)
                game.play(trial, seat, choice)
                game.play(trial, 1 - seat, last)
                assert (reply in text.splitlines()[-1]) == (trial["scores"][seat] == 1)
                # Choosing first must not change the other player's advice.
                sealed = deepcopy(state)
                game.play(sealed, 1 - seat, choice)
                match["state"] = sealed
                assert personal.tip(match, seat + 1) == text
                assert reply in personal.tip(match, 2 - seat)


def _actions(key, state):
    rich, native = _cards(key, state)
    # Personal shortcuts must be immediately visible, even with help folded.
    body = rich.text.partition("<details>")[0]
    data = [mini.callback_data(wire) for wire in re.findall(' data="([^"]+)"', body)]
    rows = re.findall(r"<tg-button-row>(.*?)</tg-button-row>", body)
    assert len(rows) <= 5 and all(row.count("<tg-button ") <= 4 for row in rows)
    buttons = [b.callback_data for row in native.keyboard.inline_keyboard for b in row]
    legal = sorted(a for row in GAMES[key].view(state).rows for _, a in row if a != "-")
    if "result" in state:
        legal = []
    if key == "rps" and "result" not in state:
        assert not data and rich.image
        assert any((b.callback_data or "").endswith(":!keys") for b in rich.keyboard.inline_keyboard[0])
        pad, _ = _cards(key, state, "keys")
        data = [b.callback_data for row in pad.keyboard.inline_keyboard for b in row]
    for controls in (data, buttons):
        assert (
            sorted(x.rsplit(":", 1)[1] for x in controls if x and x.startswith("g:") and ":!" not in x)
            == legal
        )
    return set(legal)


@pytest.mark.parametrize("key", sorted(mini_duels.GAMES))
@pytest.mark.parametrize("language", ["ru", "en", "zh"])
def test_duel_opens_with_every_control_on_mobile(key, language):
    with locales.using(language):
        state = GAMES[key].new()
        assert mini_duels.guide(key)
        assert _actions(key, state)


@pytest.mark.parametrize(
    "key,first,second",
    [
        ("rps", "0", "2"),
        ("elements", "1", "4"),
        ("tug", "0", "5"),
        ("auction", "0", "all"),
        ("bullets", "load", "guard"),
        ("unique", "1", "9"),
    ],
)
def test_a_hidden_move_never_changes_which_buttons_light_up(key, first, second):
    game = GAMES[key]
    a = game.new()
    b = deepcopy(a)
    game.play(a, 0, first)
    game.play(b, 0, second)
    assert _cards(key, a) == _cards(key, b)
    assert _actions(key, a)
    assert _cards(key, dict(a, result=1, _retired=0)) == _cards(key, dict(b, result=1, _retired=0))


@pytest.mark.parametrize(
    "key,secret",
    [
        ("bluff", {"dice": [[1] * 5, [5] * 5]}),
        ("twenty", {"hands": [["3♥", "9♣"], ["2♦", "6♠"]]}),
        ("pairs", {"deck": ["🍒", "🌵"] * 8}),
        ("balloon", {"pop": 5}),
    ],
)
def test_secret_outcomes_stay_hidden_even_after_resignation(key, secret):
    state = GAMES[key].new()
    assert _cards(key, state) == _cards(key, state | secret)
    state.update(_retired=0, result=1)
    assert _cards(key, state) == _cards(key, state | secret)
    assert not _actions(key, state)


def test_bluff_can_be_challenged_while_choosing_a_face_and_at_the_maximum():
    game = GAMES["bluff"]
    state = game.new()
    game.play(state, 0, "n3")
    game.play(state, 0, "d4")
    game.play(state, 1, "n3")
    assert _actions(game.key, state) == {"d5", "d6", "back", "call", "?dice"}
    for card in _cards(game.key, state):
        assert "3 × 4" in card.text and "3 × ?" in card.text
    game.play(state, 1, "back")
    game.play(state, 1, "n10")
    game.play(state, 1, "d6")
    assert _actions(game.key, state) == {"call", "?dice"}


def test_previous_deal_and_current_hand_are_distinct():
    game = GAMES["twenty"]
    state = game.new()
    state.update(hands=[["3♥", "9♣"], ["2♦", "6♠"]], deck=["5♣"], scores=[1, 0])
    game.play(state, 0, "hit")
    game.play(state, 0, "stand")
    assert _actions(game.key, state) == {"hit", "stand", "?hand"}
    for card in _cards(game.key, state):
        assert "5♣" not in card.text and "6♠" not in card.text
        assert locales.msg("mini_duels.stood", "🐻") in card.text
    game.play(state, 1, "stand")
    assert not _actions(game.key, state)
    assert all("5♣" in card.text and "6♠" in card.text for card in _cards(game.key, state))


def test_missed_cards_can_be_reopened_and_matched_cards_cannot():
    game = GAMES["pairs"]
    state = game.new()
    state["deck"][:3] = ["🍒", "🌵", "🌵"]
    game.play(state, 0, "0")
    assert "0" not in _actions(game.key, state)
    game.play(state, 0, "1")
    assert {"0", "1"} <= _actions(game.key, state)
    game.play(state, 1, "1")
    game.play(state, 1, "2")
    assert _actions(game.key, state).isdisjoint({"1", "2"})
    assert all("🌵" in card.text for card in _cards(game.key, state))


@pytest.mark.parametrize("lang", ("ru", "en", "zh"))
def test_face_up_numbers_match_the_public_cards_without_exposing_the_others(lang):
    game = GAMES["pairs"]
    state = game.new() | {"_mini": "rich", "_animals": ["bear", "fox"]}
    state["deck"] = ["🍒", "🌵"] + ["🍋"] * 14
    match = {"game": game.key, "state": state, "users": [1, 2], "names": ["A", "B"], "inline_id": "deck"}
    with locales.using(lang):
        game.play(state, 0, "0")
        first = locales.msg("mini_duels.card", 1, "🍒")
        for uid in match["users"]:
            tip = personal.tip(match, uid)
            assert first in tip and "🌵" not in tip and "🍋" not in tip
        game.play(state, 0, "1")
        second = locales.msg("mini_duels.card", 2, "🌵")
        before = _cards(game.key, state)
        tips = [personal.tip(match, uid) for uid in match["users"]]
        for text in [*tips, *(card.text for card in before)]:
            assert first in text and second in text and "🍋" not in text
        state["deck"][2:] = ["💎"] * 14
        assert before == _cards(game.key, state)
        assert tips == [personal.tip(match, uid) for uid in match["users"]]
        game.play(state, 1, "1")
        assert first not in personal.tip(match, 2)


def test_unique_only_reveals_completed_picks_and_preserves_their_winner():
    game = GAMES["unique"]
    state = game.new()
    for digit in ("1", "2", "3", "ok", "1", "3", "4"):
        game.play(state, state["turn"], digit)
    assert _actions(game.key, state) == {"ok", "undo", "?mine"}
    game.play(state, 1, "ok")
    assert _actions(game.key, state) == {"2", "5", "6", "7", "8", "9", "?mine"}
    for card in _cards(game.key, state):
        assert locales.msg("mini_duels.low", 2) in card.text
        assert "🐻 1 <b>2</b> 3" in card.text and "🦊 1 3 4" in card.text


@pytest.mark.parametrize("lang", ("ru", "en", "zh"))
@pytest.mark.parametrize("seat", [0, 1])
@pytest.mark.parametrize(
    "key,resource,hint,wrong",
    [("auction", "cash", "no_coins", "all"), ("tug", "energy", "no_energy", "2")],
)
def test_shared_numbers_direct_only_the_empty_seat_to_pass(lang, seat, key, resource, hint, wrong):
    game = GAMES[key]
    state = game.new()
    state[resource][seat] = 0
    with locales.using(lang):
        warning = locales.msg("mini_duels." + hint, ("🐻", "🦊")[seat])
        for card in _cards(key, state):
            visible = card.text.partition("<details>")[0]
            assert warning in visible and "🐻" in visible and "🦊" in visible
            assert locales.msg("ui.host") in visible and locales.msg("ui.guest") in visible
        before = deepcopy(state)
        with pytest.raises(Invalid, match="0"):
            game.play(state, seat, wrong)
        assert state == before
        game.play(state, seat, "0")
        for card in _cards(key, state):
            assert warning not in card.text
        game.play(state, 1 - seat, "1")
        assert state["rounds"] == 1


def test_auction_keeps_all_amounts_on_four_rows_even_with_a_pending_zero():
    game = GAMES["auction"]
    state = game.new()
    game.play(state, 0, "0")
    assert {"0", "100", "all"} <= _actions(game.key, state)
    rich, _ = _cards(game.key, state)
    assert rich.text.partition("<details>")[0].count("<tg-button-row>") == 4


@pytest.mark.parametrize("lang", ("ru", "en", "zh"))
def test_unique_marks_only_last_round_numbers_and_keeps_new_choices_private(lang):
    game = GAMES["unique"]
    state = game.new()
    for seat, triple in enumerate(("123", "257")):
        for action in (*triple, "ok"):
            game.play(state, seat, action)
    with locales.using(lang):
        rich, native = _cards("unique", state)
        assert locales.msg("mini_duels.pick_next") in rich.text
        pad = native.keyboard.inline_keyboard[:3]
        for index, button in enumerate((b for row in pad for b in row), 1):
            if index in (2, 5, 7):
                assert button.disabled and not button.callback_data
                assert button.text == f"×{index}" and button.text in rich.text
            else:
                assert button.text == str(index) and button.callback_data
        game.play(state, 1, "3")
        other = deepcopy(state)
        other["picks"][1] = [8]
        assert _cards("unique", state) == _cards("unique", other)


@pytest.mark.parametrize("lang", ("ru", "en", "zh"))
def test_only_the_last_match_taker_is_named_and_bluff_cites_real_controls(lang):
    with locales.using(lang):
        for seat, icon in enumerate(("🐻", "🦊")):
            state = GAMES["nim"].new() | {"piles": [0, 1, 0], "turn": seat}
            for card in _cards("nim", state):
                assert locales.msg("mini_duels.nim_last", icon) in card.text
        assert locales.msg("duels.bluff.my_dice") in locales.msg("mini_duels.count")
        assert locales.msg("duels.bluff.challenge") in locales.msg("mini_duels.raise")


@pytest.mark.parametrize(
    "key,changes,expected",
    [
        ("auction", {"pending": [0, None], "cash": [10, 0]}, {"0"}),
        ("tug", {"pending": [1, None], "energy": [10, 0]}, {"0"}),
        ("bullets", {"ammo": [3, 3], "shields": [True, True]}, {"shoot"}),
        ("nim", {"piles": [0, 1, 0]}, {"b1"}),
        ("balloon", {"size": 8, "pop": 9}, {"bank"}),
        ("balloon", {"size": 2}, {"bank", "pump", "patch"}),
        ("unique", {"picks": [[1, 2, 3], []]}, {"ok", "?mine", "undo"}),
    ],
)
def test_narrow_choice_states(key, changes, expected):
    state = GAMES[key].new() | changes
    assert _actions(key, state) == expected
